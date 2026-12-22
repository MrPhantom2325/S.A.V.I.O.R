"""Cut wet-field false alarms, with Sentinel-2 open water as labels, held out by flood (plan L3).

s2_referee.py showed that most of our extra water in small floods is not open water, while most of it in
the big Barak-valley floods is. Can a filter learned on some floods remove the first kind in another
flood without losing the second kind? Rules fixed before looking at any result:

  labels    Sentinel-2 L2A within 2 days, < 40% cloud, SCL 4/5/6/7. Water = MNDWI > 0 and NDWI > 0; dry =
            both <= 0; pixels where the two disagree are left out of the main score (counted in the output).
            Reflectance offset (-1000, processing baseline >= 04.00) removed before any ratio.
  sample    every 5th pixel in both directions, permanent water (our class 2) left out.
  filter    may only turn our flood pixels (class 1) into dry; it never adds flood.
  features  set A, from the map itself: probability, its mean over 11 and 51 pixels, flood share over 201
            pixels, distance to permanent water, height above the lowest ground within ~2 km (Copernicus
            DEM), WorldCover cropland / tree / built.
            set B, A plus Sentinel-1 RTC of the same pass: VV, VH (5-pixel mean, dB), VH 51-pixel mean,
            VV - VH. Passes without an RTC scene are left out of B.
  models    (1) one higher probability threshold, (2) logistic regression, (3) gradient boosting.
            vh_only (a VH darkness cut-off) was added after the first run, as a check on what set B learned.
  held out  one whole flood at a time (cachar_may2022, cachar_jun2022_district, barak_2025,
            upper_assam_2026). Cut-offs are chosen on the training floods only (best mean IoU over
            training floods). Floods weigh the same in training.
  score     IoU / precision / recall of flood vs optical water per pass; 95% intervals resample 5 km blocks.

Usage: python optical_filter.py build --pass-dir D --event E --date YYYYMMDD --out-dir O
       python optical_filter.py eval --out-dir O
"""
import argparse
import datetime as dt
import glob
import json
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

STEP = 5
FEATS_A = ["p", "p11", "p51", "flood201", "dist_perm_m", "rel_height_m", "crop", "tree", "built"]
FEATS_B = FEATS_A + ["vv", "vh", "vh51", "vv_vh"]


def catalog():
    import planetary_computer as pc
    import pystac_client
    return pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=pc.sign_inplace)


def warp(href, sh, tr, crs, how, dtype=np.float32, src_nodata=None, dst_nodata=0):
    import rasterio
    from rasterio.warp import reproject
    out = np.full(sh, dst_nodata, dtype)
    with rasterio.open(href) as s:
        reproject(rasterio.band(s, 1), out, src_nodata=src_nodata, dst_transform=tr, dst_crs=crs, resampling=how,
                  dst_nodata=dst_nodata, init_dest_nodata=True)
    return out


def ndi(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        return (a - b) / (a + b)


def build(a):
    import rasterio
    from rasterio.warp import Resampling as R
    from rasterio.warp import transform_bounds
    from scipy import ndimage

    prob_f = glob.glob(os.path.join(a.pass_dir, "*_prob_u8.tif"))[0]
    map_f = glob.glob(os.path.join(a.pass_dir, "*_disaster_map_geo.tif"))[0]
    agr_f = glob.glob(os.path.join(a.pass_dir, "gfm_agreement_*.tif"))[0]
    with rasterio.open(map_f) as s:
        cls, tr, crs, sh = s.read(1), s.transform, s.crs, s.shape
        bbox = transform_bounds(crs, "EPSG:4326", *s.bounds)
    with rasterio.open(prob_f) as s:
        pu = s.read(1)
    with rasterio.open(agr_f) as s:
        agr = s.read(1)[::STEP, ::STEP]
    sub = lambda x: x[::STEP, ::STEP]  # noqa: E731
    # the sampled pixels as a grid of their own (nearest = the same pixel centres)
    lat = tr.f + tr.e * sh[0] / 2
    m_px = abs(tr.e) * 111320
    ssh = sub(cls).shape

    # optical labels, read at full resolution so a label is one 10 m pixel
    cat = catalog()
    d = dt.datetime.strptime(a.date, "%Y%m%d")
    items = sorted(cat.search(collections=["sentinel-2-l2a"], bbox=bbox,
                              datetime=f"{d - dt.timedelta(days=2):%Y-%m-%d}/{d + dt.timedelta(days=2):%Y-%m-%d}",
                              query={"eo:cloud_cover": {"lt": 40}}).items(), key=lambda i: i.properties["eo:cloud_cover"])
    b = {k: np.zeros(ssh, np.float32) for k in ("B03", "B04", "B08", "B11")}
    have, used = np.zeros(ssh, bool), []
    for it in items:
        ok = np.isin(sub(warp(it.assets["SCL"].href, sh, tr, crs, R.nearest)), (4, 5, 6, 7)) & ~have
        if ok.mean() < 0.005:  # nothing new here (e.g. a reprocessed copy of the same tile)
            continue
        off = 1000.0 if float(it.properties.get("s2:processing_baseline", "0")) >= 4 else 0.0
        with ThreadPoolExecutor(4) as ex:
            got = list(ex.map(lambda k: sub(warp(it.assets[k].href, sh, tr, crs, R.bilinear if k == "B11" else R.average)).copy(), b))
        for k, v in zip(b, got):
            b[k][ok] = np.maximum(v[ok] - off, 1)
        have |= ok
        used.append(it.id)
    mndwi, ndwi, ndvi = ndi(b["B03"], b["B11"]), ndi(b["B03"], b["B08"]), ndi(b["B08"], b["B04"])

    # features from the map
    p = np.where(pu == 255, 0, pu).astype(np.float32) / 250
    f = {"p": sub(p), "p11": sub(ndimage.uniform_filter(p, 11)), "p51": sub(ndimage.uniform_filter(p, 51))}
    f["flood201"] = sub(ndimage.uniform_filter((cls == 1).astype(np.float32), 201))
    del p
    perm = sub(cls) == 2
    f["dist_perm_m"] = (ndimage.distance_transform_edt(~perm) * STEP * m_px).astype(np.float32) if perm.any() \
        else np.full(ssh, 1e5, np.float32)
    str_ = tr * tr.scale(STEP, STEP)
    dem = np.full(ssh, np.nan, np.float32)
    for it in cat.search(collections=["cop-dem-glo-30"], bbox=bbox).items():
        v = warp(it.assets["data"].href, ssh, str_, crs, R.bilinear, dst_nodata=np.nan)
        dem = np.where(np.isfinite(v), v, dem)
    f["rel_height_m"] = dem - ndimage.minimum_filter(np.where(np.isfinite(dem), dem, 9999), 81)
    wc = np.zeros(ssh, np.uint8)
    for it in cat.search(collections=["esa-worldcover"], bbox=bbox, datetime="2021").items():
        v = warp(it.assets["map"].href, ssh, str_, crs, R.nearest, np.uint8)
        wc = np.where(v > 0, v, wc)
    f["crop"], f["tree"], f["built"] = wc == 40, wc == 10, wc == 50

    # radar of the same pass; the scene time is in the map file name
    t = dt.datetime.strptime(os.path.basename(map_f).split("_")[4], "%Y%m%dT%H%M%S")
    rtc = list(cat.search(collections=["sentinel-1-rtc"], bbox=bbox,
                          datetime=f"{t - dt.timedelta(seconds=90):%Y-%m-%dT%H:%M:%SZ}/"
                                   f"{t + dt.timedelta(seconds=90):%Y-%m-%dT%H:%M:%SZ}").items())
    if rtc:
        for pol in ("vv", "vh"):
            v = np.zeros(sh, np.float32)
            for it in rtc:
                w = warp(it.assets[pol].href, sh, tr, crs, R.average, src_nodata=-32768)
                v = np.where(w > 0, w, v)
            good = (v > 0).astype(np.float32)

            def mean(n, v=v, good=good):
                with np.errstate(divide="ignore", invalid="ignore"):
                    return 10 * np.log10(sub(ndimage.uniform_filter(v, n)) / sub(ndimage.uniform_filter(good, n)))
            f[pol] = mean(5)
            if pol == "vh":
                f["vh51"] = mean(51)
        f["vv_vh"] = f["vv"] - f["vh"]

    keep = have & np.isin(sub(cls), (0, 1)) & np.isfinite(mndwi) & np.isfinite(ndwi) & (sub(pu) != 255)
    rr, cc = np.nonzero(keep)
    blk = int(round(5000 / (STEP * m_px)))
    out = {k: np.asarray(v)[keep].astype(np.float32) for k, v in f.items()}
    np.savez_compressed(os.path.join(a.out_dir, f"{a.event}__{a.date}.npz"), cls=sub(cls)[keep], agr=agr[keep],
                        mndwi=mndwi[keep], ndwi=ndwi[keep], ndvi=ndvi[keep], block=(rr // blk) * 1000 + cc // blk,
                        rr=rr.astype(np.int32), cc=cc.astype(np.int32), grid=np.array(ssh), **out)  # rr, cc: cell on the 5-pixel grid
    print(a.event, a.date, "samples", int(keep.sum()), "rtc scenes", len(rtc), "s2", len(used), f"lat {lat:.2f}", flush=True)


def counts(flood, water, block, nb):
    """tp, fp, fn per block."""
    return np.stack([np.bincount(block, m, nb) for m in (flood & water, flood & ~water, ~flood & water)], 1)


def prf(c):
    tp, fp, fn = c[..., 0], c[..., 1], c[..., 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        return tp / (tp + fp + fn), tp / (tp + fp), tp / (tp + fn)


def evaluate(a):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    data = {}
    for fn in sorted(glob.glob(os.path.join(a.out_dir, "*.npz"))):
        z = dict(np.load(fn))
        ev, date = os.path.basename(fn)[:-4].split("__")
        w, dry = (z["mndwi"] > 0) & (z["ndwi"] > 0), (z["mndwi"] <= 0) & (z["ndwi"] <= 0)
        ok = w | dry
        print(f"{ev} {date}: {len(ok)} samples, {1 - ok.mean():.1%} left out (indices disagree), water {w[ok].mean():.1%}; "
              f"corrected NDVI median: " + ", ".join(
                  f"{n} {np.median(z['ndvi'][z['agr'] == k]):.2f}" for k, n in ((1, 'both'), (2, 'ours only'), (0, 'neither'))
                  if (z["agr"] == k).any()))
        z = {k: v[ok] for k, v in z.items()}
        z["water"] = w[ok]
        z["block"] = np.unique(z["block"], return_inverse=True)[1]
        data[(ev, date)] = z
    events = sorted({k[0] for k in data})
    rng = np.random.default_rng(0)
    grid = np.round(np.arange(0.02, 0.99, 0.02), 2)
    res = {}

    def matrix(z, feats, m):
        return np.nan_to_num(np.stack([z[f][m] for f in feats], 1), nan=0, posinf=50, neginf=-50)

    for setname, feats in (("A", FEATS_A), ("B", FEATS_B)):
        use = {k: z for k, z in data.items() if all(f in z for f in feats)}
        evs = [e for e in events if any(k[0] == e for k in use)]
        for held in evs:
            X, y, wt = [], [], []
            for e in evs:
                if e == held:
                    continue
                ks = [k for k in use if k[0] == e]
                for k in ks:
                    z, idx = use[k], np.nonzero(use[k]["cls"] == 1)[0]
                    idx = rng.choice(idx, min(len(idx), 60000), replace=False)
                    X.append(matrix(z, feats, idx))
                    y.append(z["water"][idx])
                    wt.append(np.full(len(idx), 1 / (len(idx) * len(ks))))
            X, y, wt = np.concatenate(X), np.concatenate(y), np.concatenate(wt)
            wt *= len(wt) / wt.sum()
            lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
            lr.fit(X, y, logisticregression__sample_weight=wt)
            gb = HistGradientBoostingClassifier(max_iter=150, max_leaf_nodes=15, min_samples_leaf=500, learning_rate=0.05,
                                                early_stopping=False, random_state=0).fit(X, y, sample_weight=wt)
            scorers = {"threshold": lambda z, m: z["p"][m], "logistic": lambda z, m: lr.predict_proba(matrix(z, feats, m))[:, 1],
                       "boosting": lambda z, m: gb.predict_proba(matrix(z, feats, m))[:, 1]}
            if setname == "B":  # does a plain "dark in VH" rule do the same job? score 0-1 over -30..-10 dB
                scorers["vh_only"] = lambda z, m: np.clip((-10 - np.nan_to_num(z["vh"][m], nan=-10)) / 20, 0, 1)
            for name, sc in scorers.items():
                # cut-off: best mean IoU over the training floods
                per = {}
                for k, z in use.items():
                    if k[0] == held:
                        continue
                    m = z["cls"] == 1
                    s, wa, tot = sc(z, m), z["water"][m], z["water"].sum()
                    per.setdefault(k[0], []).append([((s >= t) & wa).sum() / max(tot + ((s >= t) & ~wa).sum(), 1) for t in grid])
                cut = float(grid[int(np.argmax(np.mean([np.mean(v, 0) for v in per.values()], 0)))])
                for k, z in use.items():
                    if k[0] != held:
                        continue
                    m = z["cls"] == 1
                    new = m.copy()
                    new[m] = sc(z, m) >= cut
                    nb = z["block"].max() + 1
                    c0, c1 = counts(m, z["water"], z["block"], nb), counts(new, z["water"], z["block"], nb)
                    pick = rng.integers(0, nb, (1000, nb))
                    dd = prf(c1[pick].sum(1))[0] - prf(c0[pick].sum(1))[0]
                    o, n = [[round(float(v), 3) for v in prf(c.sum(0))] for c in (c0, c1)]
                    q, gm = z["agr"] <= 3, np.isin(z["agr"], (1, 3))
                    gf = [[round(float(v), 3) for v in prf(np.array([(x & gm & q).sum(), (x & ~gm & q).sum(), (~x & gm & q).sum()],
                                                                    float))] for x in (m, new)]
                    res[f"{setname}|{name}|{k[0]}|{k[1]}"] = {
                        "cut": cut, "before_iou_prec_rec": o, "after_iou_prec_rec": n,
                        "vs_gfm_iou_prec_rec": gf,
                        "iou_change_ci95": [round(float(q), 3) for q in np.nanpercentile(dd, [2.5, 97.5])]}
                    print(f"{setname} {name:9s} held out {k[0]:24s}{k[1]}  cut {cut:.2f}  IoU {o[0]:.3f} -> {n[0]:.3f} "
                          f"[{np.nanpercentile(dd, 2.5):+.3f}, {np.nanpercentile(dd, 97.5):+.3f}]  "
                          f"P {o[1]:.2f} -> {n[1]:.2f}  R {o[2]:.2f} -> {n[2]:.2f}  "
                          f"vs GFM IoU {gf[0][0]:.2f} -> {gf[1][0]:.2f} (R {gf[0][2]:.2f} -> {gf[1][2]:.2f})", flush=True)
    json.dump(res, open(os.path.join(a.out_dir, "optical_filter.json"), "w"), indent=1)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build")
    b.add_argument("--pass-dir", required=True)
    b.add_argument("--event", required=True)
    b.add_argument("--date", required=True)
    b.add_argument("--out-dir", required=True)
    e = sp.add_parser("eval")
    e.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    build(a) if a.cmd == "build" else evaluate(a)


if __name__ == "__main__":
    main()
