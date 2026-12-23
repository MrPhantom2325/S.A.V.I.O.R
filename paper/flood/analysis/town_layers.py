"""Flooded town streets for every pass of the next-pass routing test (23 Dec 2026).

Same rule as urban_flood.py: built-up (WorldCover 50), VV at least 3 dB brighter than a dry scene of the same orbit (5x5 mean,
linear power), not already wet on our map. Only the dry scene is chosen by a rule here, fixed before any result: the latest
date from 1 Jan to 31 Mar of the same year, same relative orbit, that covers >= 90% of the box.
Planned use in routing, also fixed now: a flagged cell is wet with probability 0.8 and its depth is drawn between 0.3 and 1.5 m
in each sample (ASDMA's street reports in Silchar are 0.9-1.5 m). Street depths are not validated; this is an assumption.
Checks: Silchar 28 Jun 2022 on the seven ASDMA roads (was 63%) and Tezpur town 6 Jul 2024 (was 1.8%).
"""
import json
import sys
from pathlib import Path

import numpy as np
import planetary_computer as pc
import rasterio
from rasterio.warp import Resampling, transform_bounds
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import next_pass_model as npm  # noqa: E402
from optical_filter import catalog  # noqa: E402
from urban_flood import on_grid, worldcover_hrefs  # noqa: E402

OUT = Path("datasets_used/03_flood_maps/town_layers"); OUT.mkdir(parents=True, exist_ok=True)


def vv(items, sh, tr, crs):
    a = np.full(sh, np.nan, np.float32)
    for it in items:
        b = on_grid(pc.sign(it.assets["vv"].href), sh, tr, crs, Resampling.average); b[~(b > 0)] = np.nan
        a = np.where(np.isnan(a), b, a)
    ok = np.isfinite(a); den = ndimage.uniform_filter(ok.astype(np.float32), 5)
    return np.where(den > .5, ndimage.uniform_filter(np.where(ok, a, 0), 5) / np.maximum(den, 1e-6), np.nan), ok.mean()


def by_date(bbox, when):
    g = {}
    for it in catalog().search(collections=["sentinel-1-rtc"], bbox=bbox, datetime=when).items():
        g.setdefault((it.datetime.strftime("%Y%m%d"), int(it.properties["sat:relative_orbit"])), []).append(it)
    return g


for ev, key in npm.KEY.items():
    if key is None:
        continue
    built, dry = None, {}
    for d, _, m in npm.passes(ev):
        f = OUT / f"{ev}_{d}.tif"
        if f.exists():
            continue
        with rasterio.open(m) as s:
            cls, tr, crs, sh, prof = s.read(1), s.transform, s.crs, s.shape, s.profile; bbox = transform_bounds(crs, "EPSG:4326", *s.bounds)
        if built is None or built.shape != sh:
            wc = np.full(sh, np.nan, np.float32)
            for h in worldcover_hrefs(bbox):
                wc = np.where(np.isnan(wc), on_grid(h, sh, tr, crs, Resampling.mode), wc)
            built = wc == 50
        day = f"{d[:4]}-{d[4:6]}-{d[6:]}"; g = by_date(bbox, f"{day}T00:00:00Z/{day}T23:59:59Z")
        if not g:
            print("NO RTC", ev, d, flush=True); continue
        orb = max(g, key=lambda k: len(g[k]))[1]; now, _ = vv(g[(d, orb)], sh, tr, crs)
        if orb not in dry:
            c = by_date(bbox, f"{d[:4]}-01-01/{d[:4]}-03-31")
            for k in sorted((k for k in c if k[1] == orb), reverse=True):
                r, cov = vv(c[k], sh, tr, crs)
                if cov >= .9:
                    dry[orb] = (k[0], r); break
            else:
                print("NO DRY SCENE", ev, d, orb, flush=True); continue
        ref, r = dry[orb]; dv = 10 * np.log10(now / r); ok = (cls != 255) & np.isfinite(dv)
        hit = built & ok & (dv >= 3) & ~np.isin(cls, (1, 2))
        with rasterio.open(f, "w", **dict(prof, dtype="uint8", count=1, nodata=255, compress="deflate")) as o:
            o.write(np.where(ok, hit, 255).astype(np.uint8), 1)
        rec = dict(event=ev, date=d, orbit=orb, dry=ref, built_share=round(float(built.mean()), 4), built_seen=round(float(ok[built].mean()), 3),
                   flagged=round(float(hit[built & ok].mean()), 4), built_wet_on_map=round(float((cls[built & ok] == 1).mean()), 4),
                   dvv_median=round(float(np.median(dv[built & ok])), 2))
        with open(OUT / "log.jsonl", "a") as o:
            o.write(json.dumps(rec) + "\n")
        print(rec, flush=True)
