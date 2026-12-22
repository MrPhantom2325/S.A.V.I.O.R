"""Apply the fixed VH cut-off (optical_filter.py) to every pass and compare with Copernicus GFM (plan L3).

The cut-off is -16.5 dB on the 5-pixel mean VH, set from the optical labels and not changed here. It may only
turn our flood pixels (class 1) into dry. Every 5th pixel, as in optical_filter.py; permanent water left out;
only pixels where GFM and the RTC scene both have data, the same pixels before and after.

GFM is itself made from dark radar pixels, so higher agreement is partly built in and is not proof. Read:
  kept_both   share of the flood both maps agree on that survives the cut-off (the cost)
  kept_ours   share of our extra flood that survives
95% intervals resample 5 km blocks.

Usage: python vh_cutoff_passes.py --pass-dir D --out-dir O     (one JSON per pass; skips finished passes)
       python vh_cutoff_passes.py --summary --out-dir O
"""
import argparse
import datetime as dt
import glob
import json
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

CUT, STEP = -16.5, 5


def cells(href, bbox, sh, gt, crs, ovr=None):
    """Mean backscatter per output cell; the scene is read in parallel strips (one read at a time is ~5x slower)."""
    import rasterio
    from rasterio.warp import Resampling, reproject, transform_bounds
    from rasterio.windows import Window, from_bounds, transform
    kw = {} if ovr is None else {"overview_level": ovr}  # ovr 0 = the 20 m copy inside the scene
    with rasterio.open(href, **kw) as s:
        w = from_bounds(*transform_bounds("EPSG:4326", s.crs, *bbox), s.transform).round_offsets().round_lengths()
        w = w.intersection(Window(0, 0, s.width, s.height))
        st, scrs = transform(w, s.transform), s.crs

    def strip(r):
        for k in range(3):
            try:
                with rasterio.open(href, **kw) as s:
                    return s.read(1, window=Window(w.col_off, r, w.width, min(512, w.row_off + w.height - r)))
            except rasterio.errors.RasterioIOError:
                if k == 2:
                    raise
    with ThreadPoolExecutor(8) as ex:
        src = np.concatenate(list(ex.map(strip, range(int(w.row_off), int(w.row_off + w.height), 512))))
    out = np.zeros(sh, np.float32)
    reproject(src, out, src_transform=st, src_crs=scrs, src_nodata=-32768, dst_transform=gt, dst_crs=crs, dst_nodata=0,
              resampling=Resampling.average)
    return out


def one(a):
    import rasterio
    from optical_filter import catalog, prf
    from rasterio.warp import transform_bounds

    ev, date = a.pass_dir.rstrip("/").split("/")[-2:]
    out = os.path.join(a.out_dir, f"{ev}__{date}.json")
    if os.path.exists(out):
        return
    g1 = lambda p: glob.glob(os.path.join(a.pass_dir, p))[0]  # noqa: E731
    map_f = g1("*_disaster_map_geo.tif")
    with rasterio.open(map_f) as s:
        cls, tr, crs, m_px = s.read(1)[::STEP, ::STEP], s.transform, s.crs, abs(s.transform.e) * 111320
        bbox = transform_bounds(crs, "EPSG:4326", *s.bounds)
    with rasterio.open(g1("gfm_agreement_*.tif")) as s:
        agr = s.read(1)[::STEP, ::STEP]
    t = dt.datetime.strptime([x for x in os.path.basename(map_f).split("_") if len(x) == 15 and x[8] == "T"][0], "%Y%m%dT%H%M%S")
    z = "%Y-%m-%dT%H:%M:%SZ"
    items = list(catalog().search(collections=["sentinel-1-rtc"], bbox=bbox, datetime=f"{t - dt.timedelta(seconds=90):{z}}/"
                                  f"{t + dt.timedelta(seconds=90):{z}}").items())
    res = {"event": ev, "date": date, "rtc_scenes": len(items)}
    if items:
        # 5x5-pixel cells centred on the sampled pixels
        gt = tr * tr.translation(-(STEP // 2), -(STEP // 2)) * tr.scale(STEP, STEP)
        v = np.zeros(cls.shape, np.float32)
        for it in items:
            w = cells(it.assets["vh"].href, bbox, cls.shape, gt, crs)
            v = np.where(w > 0, w, v)
        q = (v > 0) & (agr <= 3) & np.isin(cls, (0, 1))
        dark = v < 10 ** (CUT / 10)
        ours, gfm = cls == 1, np.isin(agr, (1, 3))
        blk = int(round(5000 / (STEP * m_px)))
        rr, cc = np.nonzero(q)
        b = (rr // blk) * (cls.shape[1] // blk + 1) + cc // blk
        _, b = np.unique(b, return_inverse=True)
        n = b.max() + 1
        o, g, new = ours[q], gfm[q], (ours & dark)[q]
        c0, c1 = (np.stack([np.bincount(b, m, n) for m in (x & g, x & ~g, ~x & g)], 1) for x in (o, new))
        idx = np.random.default_rng(0).integers(0, n, (1000, n))
        dif = prf(c1[idx].sum(1))[0] - prf(c0[idx].sum(1))[0]
        res |= {"pixels": int(q.sum()), "flood_share_ours": o.mean(), "flood_share_new": new.mean(), "flood_share_gfm": g.mean(),
                "iou_prec_rec_before": [float(x) for x in prf(c0.sum(0))], "iou_prec_rec_after": [float(x) for x in prf(c1.sum(0))],
                "iou_change_ci95": [float(x) for x in np.nanpercentile(dif, [2.5, 97.5])],
                "kept_both": float((new & g).sum() / max((o & g).sum(), 1)),
                "kept_ours": float((new & ~g).sum() / max((o & ~g).sum(), 1))}
    json.dump(res, open(out, "w"), indent=1, default=float)
    print(ev, date, "done", len(items), flush=True)


def summary(a):
    for fn in sorted(glob.glob(os.path.join(a.out_dir, "*__*.json"))):
        r = json.load(open(fn))
        if "pixels" not in r:
            print(f"{r['event']:24s} {r['date']}  no RTC scene")
            continue
        b, n, ci = r["iou_prec_rec_before"], r["iou_prec_rec_after"], r["iou_change_ci95"]
        print(f"{r['event']:24s} {r['date']}  flood% ours {100 * r['flood_share_ours']:5.1f} -> {100 * r['flood_share_new']:5.1f}"
              f" GFM {100 * r['flood_share_gfm']:5.1f}  IoU {b[0]:.2f} -> {n[0]:.2f} [{ci[0]:+.2f}, {ci[1]:+.2f}]  "
              f"R {b[2]:.2f} -> {n[2]:.2f}  kept: both {r['kept_both']:.2f} ours only {r['kept_ours']:.2f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pass-dir")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--summary", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    summary(args) if args.summary else one(args)
