"""Score coherence loss as a town flood signal. Every rule is fixed in town_coherence_jobs.py (written before the data arrived)."""
import argparse
import glob
import json
import zipfile
from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from scipy import ndimage

D = Path("datasets_used/03_flood_maps/town_coherence")
DVV = {"silchar": "datasets_used/06_town_radar/dvv_silchar2022.tif", "tezpur": "datasets_used/06_town_radar/dvv_assam2024.tif"}
LAYER = {"silchar": "results/flood/phase1d/urban_flood_silchar2022.tif", "tezpur": "results/flood/phase1d/urban_flood_assam2024.tif"}
SEVEN = ("Public School Road", "Vivekananda Road", "Asram Road", "Church Road", "NS Avenue", "Ambika Patty", "Panchayat Road - Das Colony")
TEZPUR = (92.77, 26.61, 92.82, 26.65)


def fetch():
    import hyp3_sdk
    hy = hyp3_sdk.HyP3(); ok = True
    for k, j in json.loads((D / "jobs.json").read_text()).items():
        if glob.glob(str(D / k / "**/*_corr.tif"), recursive=True):
            continue
        job = hy.get_job_by_id(j["id"]); print(k, job.status_code)
        if not job.succeeded():
            ok = False; continue
        (D / k).mkdir(exist_ok=True)
        for z in job.download_files(D / k):
            with zipfile.ZipFile(z) as f:
                f.extract(next(n for n in f.namelist() if n.endswith("_corr.tif")), D / k)
            Path(z).unlink()
    return ok


def grid(town):
    with rasterio.open(DVV[town]) as d:
        return d.read(1), d.transform, d.shape


def coh(town, w):
    dvv, tr, sh = grid(town); out = np.full(sh, np.nan, np.float32)
    with rasterio.open(glob.glob(str(D / f"{town}_{w}/**/*_corr.tif"), recursive=True)[0]) as d:
        reproject(rasterio.band(d, 1), out, src_nodata=d.nodata if d.nodata is not None else 0, dst_nodata=np.nan, dst_transform=tr, dst_crs="EPSG:4326",
                  resampling=Resampling.bilinear)
    ok = np.isfinite(out) & (out > 0); n = ndimage.uniform_filter(ok.astype(np.float32), 5)
    return np.where(n > .5, ndimage.uniform_filter(np.where(ok, out, 0), 5) / np.maximum(n, 1e-6), np.nan)   # 5x5 mean, as for backscatter


def roads(tr):
    """Points every ~5 m along the seven ASDMA-listed roads, as (row, col, road name)."""
    P = []
    for e in json.loads(Path("results/flood/phase1d/osm_named_roads_silchar_2022-06-28.json").read_text())["elements"]:
        if e.get("tags", {}).get("name") not in SEVEN:
            continue
        g = [(p["lon"], p["lat"]) for p in e.get("geometry", [])]
        for (x0, y0), (x1, y1) in zip(g, g[1:]):
            m = np.hypot((x1 - x0) * 101000, (y1 - y0) * 110600); k = max(int(m // 5), 1)
            for t in (np.arange(k) + .5) / k:
                c, r = ~tr * (x0 + t * (x1 - x0), y0 + t * (y1 - y0)); P.append((int(r), int(c), e.get("tags", {}).get("name", "?"), m / k))
    return P


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["fetch", "score"]); ap.add_argument("--out", default="results/flood/phase1d/town_coherence.json")
    a = ap.parse_args()
    if a.cmd == "fetch":
        raise SystemExit(0 if fetch() else 3)
    S = {}
    for t in DVV:
        dvv, tr, sh = grid(t); c = {w: coh(t, w) for w in ("before", "during", "dry")}; built = np.isfinite(dvv)
        lay = rasterio.open(LAYER[t]).read(1) == 1
        S[t] = dict(tr=tr, built=built, lay=lay, use=built & (c["before"] >= .3) & np.isfinite(c["during"]), drop=c["before"] - c["during"], c=c)
    z = S["tezpur"]; tr = z["tr"]; c0, r0 = ~tr * (TEZPUR[0], TEZPUR[3]); c1, r1 = ~tr * (TEZPUR[2], TEZPUR[1])
    box = np.zeros(z["built"].shape, bool); box[int(r0):int(r1), int(c0):int(c1)] = True; tb = z["built"] & box
    fa = float(z["lay"][tb].mean()); v = np.where(z["use"], z["drop"], -9)[tb]; cut = float(np.quantile(v, 1 - fa))
    s = S["silchar"]; P = roads(s["tr"]); w = np.array([p[3] for p in P]); w /= w.sum(); near = np.ones((3, 3), bool)
    flag = s["use"] & (s["drop"] >= cut); hit = {}
    for k, m in (("present layer", s["lay"]), ("coherence", flag), ("either", s["lay"] | flag)):
        q = ndimage.binary_dilation(m, near); h = np.array([q[r, c] for r, c, *_ in P]); hit[k] = dict(road_share=float(h @ w), built_share=float(m[s["built"]].mean()))
        hit[k]["by_road"] = {n: round(float(np.average(h[[p[2] == n for p in P]], weights=w[[p[2] == n for p in P]])), 2) for n in sorted({p[2] for p in P})}
    ez = (z["lay"] | (z["use"] & (z["drop"] >= cut)))[tb].mean()
    med = {t: {k: round(float(np.nanmedian(x["c"][k][x["built"] & (box if t == "tezpur" else True)])), 3) for k in x["c"]} for t, x in S.items()}
    out = dict(tezpur_false_alarm_layer=fa, cut=cut, tezpur_false_alarm_either=float(ez), usable_built={"silchar": float(s["use"][s["built"]].mean()), "tezpur": float(z["use"][tb].mean())},
               usable_road=float(np.array([s["use"][r, c] for r, c, *_ in P]) @ w), median_coherence=med, silchar=hit)
    Path(a.out).write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
