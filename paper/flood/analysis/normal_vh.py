"""Flood = darker than normal for that place and time of year (plan item 5, "change from normal").

Our false alarms in small floods sit on fields with growing plants, which are darker than dry land in every
monsoon pass. Copernicus GFM compares each pixel with its own normal backscatter for that time of year. This
script builds that normal from Sentinel-1 RTC (Planetary Computer) and applies it to our map.
Rules, fixed 22 Dec 2026 before any result:

  normal    per 5x5-pixel cell (the grid of optical_filter.py / vh_cutoff_passes.py), the median VH (dB) of all
            passes from OTHER years, same relative orbit, within 30 days of the pass's day of year; at least 5
            such passes, else the cell is left as it was. Scenes: 1 Apr - 10 Sep 2017-2026, Sentinel-1A only, the
            orbits our passes use, read from the 20 m copy inside each scene (to keep the download short; a
            median over many dates needs no more detail).
  rule      our flood pixel (class 1) on open land (WorldCover 20 shrub, 30 grass, 40 crop, 60 bare, 90 herbaceous
            wetland, 100 moss) becomes dry unless VH today <= normal - X dB. Tree (10) and built (50) land are never
            touched: the blanket VH cut-off (vh_cutoff_passes.py) showed that removing flood there removes villages.
            Amendment, 22 Dec, after one code test on 29 Apr 2022 with a partial normal (5 dates): a cell whose normal
            is itself water-dark (normal <= -23 dB, the water threshold of seasonal_water.py) is never dropped. The
            first version deleted lakes and wetlands that are dark both normally and today (it kept only 40% of the
            flood Copernicus also maps); that water is real and matters for routing.
  X         chosen from 1, 2, 3, 4, 5 dB on the 2022 Cachar events only (best mean IoU against optical water,
            optical_filter.py labels); then fixed and tested on Barak 2025, Upper Assam 2026, Assam 2024.
  checks    IoU / precision / recall against optical water; agreement with GFM and how much of the flood both maps
            agree on is kept; people on flooded ground against ASDMA (circle_check.py) on the same-day dates.

Usage: python normal_vh.py fetch --map REF_disaster_map_geo.tif --box NAME --orbits 41,77 --out-dir O
       python normal_vh.py score --pass-dir D --box NAME --normals O --optical OPT_DIR --out-dir R   (one JSON per pass)
       python normal_vh.py summary --out-dir R
"""
import argparse
import datetime as dt
import glob
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

STEP = 5


def grid(map_f):
    import rasterio
    from rasterio.warp import transform_bounds
    with rasterio.open(map_f) as s:
        tr, crs, sh = s.transform, s.crs, s.shape
        bbox = transform_bounds(crs, "EPSG:4326", *s.bounds)
    gt = tr * tr.translation(-(STEP // 2), -(STEP // 2)) * tr.scale(STEP, STEP)
    return gt, crs, (len(range(0, sh[0], STEP)), len(range(0, sh[1], STEP))), bbox


def fetch(a):
    from optical_filter import catalog
    from vh_cutoff_passes import cells
    gt, crs, sh, bbox = grid(a.map)
    out = os.path.join(a.out_dir, a.box)
    os.makedirs(out, exist_ok=True)
    groups = {}
    for y in range(2017, 2027):
        for it in catalog().search(collections=["sentinel-1-rtc"], bbox=bbox, datetime=f"{y}-04-01/{y}-09-10").items():
            if str(it.properties.get("platform")).lower() != "sentinel-1a" or int(it.properties["sat:relative_orbit"]) not in a.orbits:
                continue
            k = (it.datetime.strftime("%Y%m%d"), int(it.properties["sat:relative_orbit"]))
            groups.setdefault(k, []).append(it)
    todo = [k for k in sorted(groups) if not os.path.exists(os.path.join(out, f"{k[0]}_{k[1]:03d}.npz"))]
    print(a.box, len(groups), "date+orbit groups,", len(todo), "to fetch", flush=True)

    def one(k):
        v = np.zeros(sh, np.float32)
        for it in groups[k]:
            for t in range(3):  # noqa: B007
                try:
                    import planetary_computer as pc  # sign now: links signed at search time expire after ~1 h
                    w = cells(pc.sign(it.assets["vh"].href), bbox, sh, gt, crs, ovr=0)
                    break
                except Exception as e:  # noqa: BLE001  (network hiccups; three tries, then the group is skipped)
                    if t == 2:
                        print("skip", k, it.id, e, flush=True)
                        return
            v = np.where(w > 0, w, v)
        with np.errstate(divide="ignore"):
            db = np.where(v > 0, 10 * np.log10(v), np.nan).astype(np.float16)
        np.savez_compressed(os.path.join(out, f"{k[0]}_{k[1]:03d}.npz"), vh_db=db, cover=float((v > 0).mean()))
        print(k, "cover", round(float((v > 0).mean()), 2), flush=True)
    with ThreadPoolExecutor(a.jobs) as ex:
        list(ex.map(one, todo))


XS = (1, 2, 3, 4, 5)
OPEN = (20, 30, 40, 60, 90, 100)


def pass_info(pass_dir):
    m = glob.glob(os.path.join(pass_dir, "*_disaster_map_geo.tif"))[0]
    t = dt.datetime.strptime([x for x in os.path.basename(m).split("_") if len(x) == 15 and x[8] == "T"][0], "%Y%m%dT%H%M%S")
    return m, t


def today_and_normal(a):
    """Today's VH per cell, its relative orbit, the normal (median of other years), WorldCover, on the cell grid.
    Cached per pass in --cache."""
    from optical_filter import catalog, warp
    from rasterio.warp import Resampling as R
    from vh_cutoff_passes import cells
    m, t = pass_info(a.pass_dir)
    ev, date = a.pass_dir.rstrip("/").split("/")[-2:]
    cf = os.path.join(a.cache, f"{ev}__{date}.npz")
    if os.path.exists(cf):
        z = np.load(cf)
        return {k: z[k] for k in z.files}
    gt, crs, sh, bbox = grid(m)
    cat = catalog()
    z = "%Y-%m-%dT%H:%M:%SZ"
    items = list(cat.search(collections=["sentinel-1-rtc"], bbox=bbox, datetime=f"{t - dt.timedelta(seconds=90):{z}}/"
                            f"{t + dt.timedelta(seconds=90):{z}}").items())
    v = np.zeros(sh, np.float32)
    for it in items:
        w = cells(it.assets["vh"].href, bbox, sh, gt, crs)
        v = np.where(w > 0, w, v)
    with np.errstate(divide="ignore"):
        today = np.where(v > 0, 10 * np.log10(v), np.nan).astype(np.float32)
    orbit = int(items[0].properties["sat:relative_orbit"]) if items else -1
    doy = t.timetuple().tm_yday
    use = []
    for f in sorted(glob.glob(os.path.join(a.normals, a.box, "*.npz"))):
        d, o = os.path.basename(f)[:-4].split("_")
        dd = dt.datetime.strptime(d, "%Y%m%d")
        if int(o) == orbit and dd.year != t.year and abs(dd.timetuple().tm_yday - doy) <= 30:
            use.append(np.load(f)["vh_db"].astype(np.float32))
    st = np.stack(use) if use else np.full((1,) + sh, np.nan, np.float32)
    n = np.isfinite(st).sum(0)
    with np.errstate(all="ignore"):
        normal = np.where(n >= 5, np.nanmedian(st, 0), np.nan).astype(np.float32)
    wc = np.zeros(sh, np.uint8)
    for it in cat.search(collections=["esa-worldcover"], bbox=bbox, datetime="2021").items():
        w = warp(it.assets["map"].href, sh, gt, crs, R.mode, np.uint8)
        wc = np.where(w > 0, w, wc)
    out = {"today": today, "normal": normal, "n_normal": n.astype(np.int16), "wc": wc, "orbit": np.array(orbit),
           "n_dates": np.array(len(use))}
    os.makedirs(a.cache, exist_ok=True)
    np.savez_compressed(cf, **out)
    return out


def keep_mask(cls, z, x):
    """Flood pixels kept by the rule at drop threshold x (cell grid)."""
    open_land = np.isin(z["wc"], OPEN)
    darker = z["today"] <= z["normal"] - x
    judged = np.isfinite(z["today"]) & np.isfinite(z["normal"]) & (z["normal"] > -23)
    return (cls == 1) & ~(open_land & judged & ~darker)


def score(a):
    import json

    import rasterio
    from optical_filter import prf
    ev, date = a.pass_dir.rstrip("/").split("/")[-2:]
    out = os.path.join(a.out_dir, f"{ev}__{date}.json")
    if os.path.exists(out):
        return
    m, _ = pass_info(a.pass_dir)
    with rasterio.open(m) as s:
        cls = s.read(1)[::STEP, ::STEP]
    with rasterio.open(glob.glob(os.path.join(a.pass_dir, "gfm_agreement_*.tif"))[0]) as s:
        agr = s.read(1)[::STEP, ::STEP]
    z = today_and_normal(a)
    res = {"event": ev, "date": date, "orbit": int(z["orbit"]), "normal_dates": int(z["n_dates"]),
           "share_flood_judged": float((np.isfinite(z["normal"]) & np.isfinite(z["today"]) & np.isin(z["wc"], OPEN))[cls == 1].mean())
           if (cls == 1).any() else None, "x": {}}
    opt = os.path.join(a.optical, f"{ev}__{date}.npz")
    o = np.load(opt) if os.path.exists(opt) else None
    q = np.isin(cls, (0, 1)) & (agr <= 3)
    g = np.isin(agr, (1, 3))
    ours = cls == 1
    for x in (0,) + XS:
        k = ours if x == 0 else keep_mask(cls, z, x)
        c = np.array([(k & g & q).sum(), (k & ~g & q).sum(), (~k & g & q).sum()], float)
        r = {"flood_share": float(k[q].mean()), "gfm_iou_prec_rec": [float(v) for v in prf(c)],
             "kept_both": float((k & g & q).sum() / max((ours & g & q).sum(), 1)),
             "kept_ours_only": float((k & ~g & q).sum() / max((ours & ~g & q).sum(), 1))}
        if o is not None and "rr" in o.files:
            kk = k[o["rr"], o["cc"]]
            w, d = (o["mndwi"] > 0) & (o["ndwi"] > 0), (o["mndwi"] <= 0) & (o["ndwi"] <= 0)
            sel = w | d
            r["optical_iou_prec_rec"] = [float(v) for v in prf(np.array([(kk & w & sel).sum(), (kk & d).sum(), (~kk & w).sum()], float))]
        res["x"][str(x)] = r
    json.dump(res, open(out, "w"), indent=1)
    print(ev, date, "orbit", res["orbit"], "normal dates", res["normal_dates"], "judged", res["share_flood_judged"], flush=True)


def summary(a):
    import json
    rows = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(a.out_dir, "*__*.json")))]
    train = [r for r in rows if r["event"].startswith("cachar_") and "optical_iou_prec_rec" in r["x"]["0"]]
    if train:
        best = max(XS, key=lambda x: np.mean([r["x"][str(x)]["optical_iou_prec_rec"][0] for r in train]))
        print("X chosen on", [r["date"] for r in train], "->", best, "dB",
              {x: round(float(np.mean([r["x"][str(x)]["optical_iou_prec_rec"][0] for r in train])), 3) for x in XS})
    for r in rows:
        b = r["x"]["0"]
        line = f"{r['event']:24s} {r['date']} n={r['normal_dates']:2d} flood% {100 * b['flood_share']:5.1f} GFM IoU {b['gfm_iou_prec_rec'][0]:.2f}"
        for x in XS:
            e = r["x"][str(x)]
            line += f" | X{x} {100 * e['flood_share']:4.1f}% {e['gfm_iou_prec_rec'][0]:.2f} kb {e['kept_both']:.2f}"
            if "optical_iou_prec_rec" in e:
                line += f" opt {b['optical_iou_prec_rec'][0]:.2f}->{e['optical_iou_prec_rec'][0]:.2f}"
        print(line)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    f = sp.add_parser("fetch")
    f.add_argument("--map", required=True)
    f.add_argument("--box", required=True)
    f.add_argument("--out-dir", required=True)
    f.add_argument("--orbits", type=lambda x: [int(v) for v in x.split(",")], required=True)
    f.add_argument("--jobs", type=int, default=3)
    s_ = sp.add_parser("score")
    s_.add_argument("--pass-dir", required=True)
    s_.add_argument("--box", required=True)
    s_.add_argument("--normals", required=True)
    s_.add_argument("--optical", required=True)
    s_.add_argument("--cache", required=True)
    s_.add_argument("--out-dir", required=True)
    m_ = sp.add_parser("summary")
    m_.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    if a.cmd == "score":
        os.makedirs(a.out_dir, exist_ok=True)
    {"fetch": fetch, "score": score, "summary": summary}[a.cmd](a)
