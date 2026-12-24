"""Village-level check with census village polygons (23 Dec 2026). Follows village_check.py, which could place only 36 villages.

Polygons: SHRUG 2.2 open polygons (2011 census villages, CC BY-NC-SA 4.0; borders are 0-1 km out). Cachar district = 316.
Lists: Cachar district cumulative reports (wave 1 = 14-25 May 2022, wave 2 = 18-30 Jun 2022, whole year 2022).
Rules fixed before any score was seen:
  match    name and part number both agree; name spelling similarity >= 0.88; a village matched twice, or a name+part that
           is not unique in the district, is dropped.
  classes  listed in May (1) vs listed in 2022 but not in May (0). Both carry the official spelling.
  measure  share of the polygon's judged, non-permanent-water pixels that are flooded on 23 or 25 May 2022.
  score    AUC; intervals resample 5 km blocks, as neighbouring villages flood together (changed from single villages after
           the first run, which gave narrower intervals); ours and Copernicus on the same villages, and the paired difference.
  baseline mean FABDEM height of the village (lower = more likely flooded): a map must beat simply knowing which is low.
  check    all matched census villages not listed in May as class 0 (spelling misses then count as "not affected").
"""
import argparse
import difflib
import glob
import json
import re
import unicodedata
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.warp import Resampling, reproject

ap = argparse.ArgumentParser()
ap.add_argument("--reports", type=Path, required=True); ap.add_argument("--villages", type=Path, required=True)
ap.add_argument("--passes", type=Path, nargs="+", required=True)
ap.add_argument("--dem", nargs="+", default=[f"flood-management/data/fabdem/fabdem_{t}.tif" for t in ("N24E092", "N24E093", "N25E092", "N25E093")]); ap.add_argument("--out", type=Path, required=True)
a = ap.parse_args()
ROM = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12, "xiii": 13, "xiv": 14, "xv": 15}


def norm(s):
    """'Khelma Part - VII' -> ('khelma', 7); tea estates and grants keep their words, abbreviated alike."""
    s = unicodedata.normalize("NFKD", s.replace("–", "-")).encode("ascii", "ignore").decode().lower()
    m = re.search(r"[\s\-(]*\b(?:part|pt)\b[\s.\-]*([ivx]+|\d+)\b", s); part = 0
    if m:
        part = ROM.get(m[1], int(m[1]) if m[1].isdigit() else 0); s = s[:m.start()]
    else:
        m = re.search(r"[\s\-]+([ivx]+|\d+)\s*$", s)
        if m and (m[1].isdigit() or m[1] in ROM):
            part = int(m[1]) if m[1].isdigit() else ROM[m[1]]; s = s[:m.start()]
    s = re.sub(r"\bt\.?\s*e\.?(?=\s|$|\W)|\btea (estate|garden)\b|\bcha bagicha\b|\bbagicha\b", " te", s)
    s = re.sub(r"\bgr\.?(?=\s|$)|\bgrant\b", " grant", s); s = re.sub(r"\bf\.?\s*v\.?(?=\s|$)", " fv", s)
    return re.sub(r"[^a-z]", "", s), part


def names(f):
    t = re.sub(r"=== page \d+", "", (a.reports / f"{f}.txt").read_text()); i = t.index("Name of Villages") + 16
    t = re.sub(r"\s+", " ", t[i:i + re.search(r"\n\s*Crop ", t[i:]).start()])
    return {norm(x) for x in t.split(",")} - {("", 0)}


w1, w2, year = names("wave1_20220514_0525"), names("wave2_20220618_0630"), names("cumulative_2022"); year |= w1 | w2
v = gpd.read_file(a.villages); v = v[v.pc11_district_id.astype(int) == 316].reset_index(drop=True)
v["k"] = [norm(str(x)) for x in v.town_village_name]
v = v[~v.k.duplicated(keep=False) & (v.k != ("", 0))].reset_index(drop=True)
hit = []
for n, p in v.k:
    c = [m for m, q in year if q == p]
    m = [n] if n in c else difflib.get_close_matches(n, c, 1, .88)
    hit.append((m[0], p) if m else None)
v["hit"] = hit; dup = v.hit.notna() & v.hit.duplicated(keep=False); v.loc[dup, "hit"] = None
v["may"] = [h in w1 if h else False for h in v.hit]
print(f"official 2022 names {len(year)}, May {len(w1)}; unique census villages {len(v)}, matched {v.hit.notna().sum()}, "
      f"of them listed in May {int(v.may.sum())}, only later {int((v.hit.notna() & ~v.may).sum())}")

fs = {"ours": [glob.glob(str(p / "*_disaster_map_geo.tif"))[0] for p in a.passes], "copernicus": [glob.glob(str(p / "gfm_agreement_*.tif"))[0] for p in a.passes]}
with rasterio.open(fs["ours"][0]) as d:
    tr, sh = d.transform, d.shape
lab = rasterize(((g, i + 1) for i, g in enumerate(v.geometry)), out_shape=sh, transform=tr, dtype="int32")
n = len(v) + 1


def read(f):
    with rasterio.open(f) as d:
        return d.read(1)


perm = np.any([read(f) == 2 for f in fs["ours"]], 0)
for who, val in (("ours", (1,)), ("copernicus", (1, 3))):
    r = [read(f) for f in fs[who]]; ok = np.any([x != 255 for x in r], 0) & ~perm; fl = np.any([np.isin(x, val) for x in r], 0) & ok
    tot = np.bincount(lab[ok], minlength=n)[1:]; v[who] = np.where(tot >= 200, np.bincount(lab[fl], minlength=n)[1:] / np.maximum(tot, 1), np.nan)
z = np.full(sh, np.nan, np.float32)
for f in a.dem:
    with rasterio.open(f) as d:
        q = np.full(sh, np.nan, np.float32)
        reproject(rasterio.band(d, 1), q, src_nodata=d.nodata, dst_nodata=np.nan, dst_transform=tr, dst_crs="EPSG:4326", resampling=Resampling.bilinear)
    z = np.where(np.isnan(z), q, z)
# 25 Dec 2026: only the tile N24E092 was read, and villages past 93 E or 25 N got a mean height of 0, the "lowest" of all (0.696 for height, should be ~0.77).
# Now all four tiles are read, a village needs heights on 95% of its cells, and the run stops if a scored village has none.
g = np.isfinite(z); cells = np.bincount(lab.ravel(), minlength=n)[1:]; got = np.bincount(lab[g], minlength=n)[1:]
v["low"] = np.where(got >= .95 * np.maximum(cells, 1), -np.bincount(lab[g], z[g], n)[1:] / np.maximum(got, 1), np.nan)
bad = v[["ours", "copernicus"]].notna().all(axis=1) & v.low.isna()
if bad.any():
    raise SystemExit(f"{int(bad.sum())} scored villages have no height: add the missing --dem tiles")


def auc(s, y):
    p, q = s[y], s[~y]
    return float((p[:, None] > q).mean() + .5 * (p[:, None] == q).mean())


out = dict(official_2022=len(year), census_villages=len(v)); rng = np.random.default_rng(0)
for lab_, sel in (("main: later in 2022", v.hit.notna()), ("check: all other villages", v.k.notna())):
    w = v[sel & v[["ours", "copernicus"]].notna().all(axis=1)]; y = w.may.to_numpy(bool); S = {k: w[k].to_numpy() for k in ("ours", "copernicus", "low")}
    c = w.geometry.to_crs(32646).centroid; bl = np.unique((c.x // 5000).astype(int) * 10000 + (c.y // 5000).astype(int), return_inverse=True)[1]
    mem = [np.flatnonzero(bl == q) for q in range(bl.max() + 1)]; b = {k: [] for k in S}
    for _ in range(3000):
        i = np.concatenate([mem[q] for q in rng.integers(0, len(mem), len(mem))])
        for k in S:
            b[k].append(auc(S[k][i], y[i]))
    res = dict(n_may=int(y.sum()), n_other=int((~y).sum()), n_blocks=len(mem))
    for k in S:
        res[k] = dict(auc=round(auc(S[k], y), 3), ci=np.percentile(b[k], [2.5, 97.5]).round(3).tolist(),
                      mean_may=round(float(S[k][y].mean()), 3), mean_other=round(float(S[k][~y].mean()), 3))
    for k in ("copernicus", "low"):
        res[f"ours-{k}"] = [round(res["ours"]["auc"] - res[k]["auc"], 3)] + np.percentile(np.subtract(b["ours"], b[k]), [2.5, 97.5]).round(3).tolist()
    out[lab_] = res; print(lab_, json.dumps(res, indent=1))
a.out.parent.mkdir(parents=True, exist_ok=True); a.out.write_text(json.dumps(out, indent=1))
v[v.hit.notna()][["town_village_name", "hit", "may", "ours", "copernicus", "low"]].to_csv(a.out.with_suffix(".csv"), index=False)
