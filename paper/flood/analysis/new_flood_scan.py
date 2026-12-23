"""Pick unseen floods for the second forecast test from Copernicus GFM's archive, before any of our own maps of them exist (23 Dec 2026).

For every Sentinel-1 pass in June-September 2016-2025 over the three routing areas: share of the area GFM maps as flood (100 m reading).
Choice rule, set before scanning: leave out area-years already used (Barak 2022 and 2025, Tezpur 2024, Upper Assam 2026) and anything used to train
the mapping model; rank the rest by the peak share among passes covering at least 80% of the area; take the top year per area, then the next highest overall,
never two of the same year and area, at least four in total. Two or more of the three areas must be in the set kept aside for the test.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import urllib.request

import numpy as np
import rasterio
from rasterio.warp import Resampling, transform_bounds
from rasterio.windows import from_bounds

BOX = {"barak": (92.65, 24.7, 92.95, 24.95), "tezpur": (92.729404, 26.497426, 93.030476, 26.762697), "upper": (94.489915, 26.866213, 94.787867, 27.132382)}
OUT = Path("datasets_used/03_flood_maps/new_flood_scan.json"); D = json.loads(OUT.read_text()) if OUT.exists() else {}


def search(bb, y):
    body = dict(collections=["GFM"], bbox=list(bb), limit=100, datetime=f"{y}-06-01T00:00:00Z/{y}-09-30T23:59:59Z"); url, F = "https://stac.eodc.eu/api/v1/search", []
    while url:
        r = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"}); j = json.load(urllib.request.urlopen(r, timeout=120)); F += j["features"]
        n = [k for k in j.get("links", []) if k["rel"] == "next"]; url = n[0]["href"] if n else None; body = n[0].get("body", body) if n else None
    return F


def read(it, bb):
    with rasterio.open("/vsicurl/" + it["assets"]["ensemble_flood_extent"]["href"]) as s:
        w = from_bounds(*transform_bounds("EPSG:4326", s.crs, *bb), s.transform)
        a = s.read(1, window=w, boundless=True, fill_value=255, out_shape=(int(w.height // 5), int(w.width // 5)), resampling=Resampling.nearest)
    return a


for area, bb in BOX.items():
    for y in range(2016, 2026):
        k = f"{area}_{y}"
        if k in D:
            continue
        day = {}
        for it in search(bb, y):
            day.setdefault(it["properties"]["datetime"][:10], []).append(it)

        def one(d):
            A = []
            for it in day[d]:
                for _ in range(3):
                    try:
                        A.append(read(it, bb)); break
                    except Exception:
                        pass
            if not A:
                return d, None
            seen = np.any([a != 255 for a in A], 0); wet = np.any([a == 1 for a in A], 0)
            return d, (round(float(seen.mean()), 3), round(float(wet.sum() / max(seen.sum(), 1)), 4))
        with ThreadPoolExecutor(6) as ex:
            R = {d: v for d, v in ex.map(one, sorted(day)) if v}
        D[k] = R; OUT.write_text(json.dumps(D)); ok = {d: v[1] for d, v in R.items() if v[0] >= .8}
        print(k, "passes", len(R), "full", len(ok), "top", sorted(ok.items(), key=lambda x: -x[1])[:3], flush=True)
