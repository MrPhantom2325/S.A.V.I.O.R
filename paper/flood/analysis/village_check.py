"""Village-level check against the Cachar district's own lists of affected villages (22-23 Dec 2026).

Lists: cachar.assam.gov.in cumulative reports, 14-25 May 2022 (wave 1), 18-30 Jun 2022 (wave 2), whole year 2022.
Locations: OpenStreetMap place points with a matching name inside Cachar's revenue circles (spelling match >= 0.88).
Question: do villages listed in May have more mapped flood around them on 23/25 May than villages listed only later?
Fixed before looking at any score: "not flooded in May" = listed in 2022 but not in wave 1 (so both groups carry the
official spelling); village parts are merged (Part I, II ...); names placed more than once are dropped; flood share =
share of land pixels in class 1 on 23 or 25 May within 500 m (main), 250 m and 1 km (checks); score = AUC, bootstrap CI.
A village is "affected" for crops, roads or people anywhere in it, and lists run 12 days, so a perfect AUC is not expected.
"""
import argparse, collections, difflib, glob, json, re, unicodedata
from pathlib import Path
import numpy as np, rasterio
from rasterio.windows import from_bounds
from rasterio.warp import transform
from shapely.geometry import Point, shape

ap = argparse.ArgumentParser()
ap.add_argument("--reports", type=Path, required=True)
ap.add_argument("--passes", type=Path, nargs="+", required=True, help="pass folders; flooded if flooded in any")
ap.add_argument("--circles", type=Path, default=Path("results/flood/inputs/subdistricts_study_areas.geojson"))
ap.add_argument("--circle-names", nargs="+", default=["Katigor", "Udarbond", "Udharbond", "Sonai", "Lakhipur", "Silchar"])
ap.add_argument("--out", type=Path, required=True)
a = ap.parse_args()


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(part|pt)\b.*", "", s)
    return re.sub(r"[^a-z]", "", s)


def names(f):
    t = re.sub(r"=== page \d+", "", (a.reports / f"{f}.txt").read_text())
    i = t.index("Name of Villages") + 16
    return {norm(x) for x in re.sub(r"\s+", " ", t[i:i + re.search(r"\n\s*Crop ", t[i:]).start()]).split(",")} - {""}


w1, w2, year = names("wave1_20220514_0525"), names("wave2_20220618_0630"), names("cumulative_2022")
year |= w1 | w2
polys = [shape(f["geometry"]) for f in json.loads(a.circles.read_text())["features"]
         if any(k.lower() in f["properties"]["shapeName"].lower() for k in a.circle_names)]
polys = [p for p in polys if 92.4 < p.centroid.x < 93.3 and 24.3 < p.centroid.y < 25.2]  # another Lakhipur is in Goalpara
assert polys, "no circle matches the district"
place = collections.defaultdict(list)
osm_in = 0
for e in json.loads((a.reports / "osm_places.json").read_text())["elements"]:
    t, c = e.get("tags", {}), e.get("center", e)
    if "name" not in t or not any(p.contains(Point(c["lon"], c["lat"])) for p in polys):
        continue
    osm_in += 1
    n = norm(t.get("name:en", t["name"]))
    m = [n] if n in year else difflib.get_close_matches(n, year, 1, 0.88)
    if m:
        place[m[0]].append((c["lon"], c["lat"]))
rows = [(n, *v[0], n in w1) for n, v in sorted(place.items()) if len(v) == 1]
print(f"circles {len(polys)}, OSM places in them {osm_in}, matched {len(place)}, unique {len(rows)}, "
      f"listed in May {sum(r[3] for r in rows)}, only later {sum(not r[3] for r in rows)}")


def share(paths, val, bad, lon, lat, r):
    hit = land = None
    for p in paths:
        with rasterio.open(p) as d:
            x, y = (v[0] for v in transform("EPSG:4326", d.crs, [lon], [lat]))
            k = 1 if d.crs.is_projected else 1 / 111320
            kx = k if d.crs.is_projected else k / np.cos(np.radians(lat))
            z = d.read(1, window=from_bounds(x - r * kx, y - r * k, x + r * kx, y + r * k, d.transform).round_offsets().round_lengths(),
                       boundless=True, fill_value=255)
        yy, xx = np.indices(z.shape)
        c = ((yy / (z.shape[0] - 1) - .5) ** 2 + (xx / (z.shape[1] - 1) - .5) ** 2) <= .25
        f, l = np.isin(z, val) & c, ~np.isin(z, bad) & c
        hit, land = (f, l) if hit is None or hit.shape != f.shape else (hit | f, land | l)
    return hit.sum() / land.sum() if land.sum() > 50 else np.nan


def auc(p, n):
    return float((p[:, None] > n).mean() + .5 * (p[:, None] == n).mean())


ours = [glob.glob(str(p / "*_disaster_map_geo.tif"))[0] for p in a.passes]
gfm = [glob.glob(str(p / "gfm_agreement_*.tif"))[0] for p in a.passes]
rng = np.random.default_rng(0)
out = dict(n_matched=len(rows), villages=[r[0] for r in rows], listed_in_may=[bool(r[3]) for r in rows])
for who, ps, val, bad in (("ours", ours, [1], [2, 255]), ("copernicus", gfm, [1, 3], [255])):
    for r in (500, 250, 1000):
        s = np.array([share(ps, val, bad, lo, la, r) for _, lo, la, _ in rows])
        y = np.array([q[3] for q in rows]); ok = np.isfinite(s); p, n = s[ok & y], s[ok & ~y]
        b = [auc(rng.choice(p, len(p)), rng.choice(n, len(n))) for _ in range(5000)]
        ci = np.percentile(b, [2.5, 97.5]).round(2).tolist()
        out[f"{who}_{r}m"] = dict(n_listed=len(p), n_later=len(n), auc=round(auc(p, n), 3), ci=ci,
                                  mean_listed=round(float(p.mean()), 3), mean_later=round(float(n.mean()), 3))
        print(who, r, out[f"{who}_{r}m"])
a.out.parent.mkdir(parents=True, exist_ok=True)
a.out.write_text(json.dumps(out, indent=1))
