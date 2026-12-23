"""How much does the town layer depend on which dry scene it is compared with? (23 Dec 2026)

Every same-orbit scene from 1 Jan to 31 Mar of the flood year is used in turn as the dry scene, plus their per-pixel median, with the rule
unchanged (built-up, VV rise >= 3 dB, not already wet). Silchar: seven ASDMA roads on 28 Jun 2022 (after the embankment broke on 19-20 Jun)
and 16 Jun 2022 (before). Tezpur town: 6 Jul 2024, nobody affected there. Also reported: the rise in excess of the built-up median, which
removes a whole-town shift from wet surfaces.
"""
import json
import time
from pathlib import Path

import numpy as np
import planetary_computer as pc
import rasterio
from rasterio.warp import Resampling
from scipy import ndimage
from optical_filter import catalog
from town_coherence import TEZPUR, roads
from urban_flood import on_grid

C = Path("datasets_used/03_flood_maps/town_layers/ref"); C.mkdir(parents=True, exist_ok=True)
P1 = "datasets_used/03_flood_maps/phase1e_passes/results_flood_phase1e/"
B = {"silchar": ("datasets_used/06_town_radar/dvv_silchar2022.tif", P1 + "silchar2022/", ["20220628", "20220616"], 2022, 41, (92.76, 24.79, 92.83, 24.85)),
     "tezpur": ("datasets_used/06_town_radar/dvv_assam2024.tif", P1 + "assam2024/", ["20240706"], 2024, 143, TEZPUR)}


def scene(town, day, items, tr, crs, sl, sh):
    f = C / f"{town}_{day}.npy"
    if f.exists():
        return np.load(f)
    t2 = tr * tr.translation(sl[1].start, sl[0].start); n = (sl[0].stop - sl[0].start, sl[1].stop - sl[1].start); a = np.full(n, np.nan, np.float32)
    for it in items:
        for k in range(5):
            try:
                b = on_grid(pc.sign(it.assets["vv"].href.split("?")[0]), n, t2, crs, Resampling.average); break
            except Exception as e:
                print("retry", day, type(e).__name__, flush=True); time.sleep(10 * (k + 1))
        else:
            raise SystemExit(f"could not read {day}")
        b[~(b > 0)] = np.nan; a = np.where(np.isnan(a), b, a)
    ok = np.isfinite(a); den = ndimage.uniform_filter(ok.astype(np.float32), 5)
    a = np.where(den > .5, ndimage.uniform_filter(np.where(ok, a, 0), 5) / np.maximum(den, 1e-6), np.nan); np.save(f, a); return a


out = {}
for town, (g, passes, days, yr, orb, bb) in B.items():
    with rasterio.open(g) as d:
        built, tr, crs, sh = np.isfinite(d.read(1)), d.transform, d.crs, d.shape
    c0, r0 = ~tr * (bb[0], bb[3]); c1, r1 = ~tr * (bb[2], bb[1]); sl = np.s_[int(r0):int(r1), int(c0):int(c1)]; bu = built[sl]

    def find(when):
        r = {}
        for it in catalog().search(collections=["sentinel-1-rtc"], bbox=list(bb), datetime=when).items():
            if int(it.properties["sat:relative_orbit"]) == orb:
                r.setdefault(it.datetime.strftime("%Y%m%d"), []).append(it)
        return r
    dry = find(f"{yr}-01-01/{yr}-03-31"); R = {k: scene(town, k, v, tr, crs, sl, sh) for k, v in sorted(dry.items())}
    R["median"] = np.nanmedian(np.stack(list(R.values())), 0)
    P = [(r - sl[0].start, c - sl[1].start, m) for r, c, _, m in roads(tr)] if town == "silchar" else []
    for day in days:
        now = scene(town, day, find(f"{day[:4]}-{day[4:6]}-{day[6:]}")[day], tr, crs, sl, sh)
        cls = rasterio.open(next(Path(passes + day).glob("*disaster_map_geo.tif"))).read(1); assert cls.shape == sh
        wet = np.isin(cls[sl], (1, 2))
        for k, ref in R.items():
            dv = 10 * np.log10(now / ref); ok = bu & np.isfinite(dv); m = float(np.median(dv[ok])); rec = dict(median_rise=round(m, 2))
            for tag, sub in (("rule", 0), ("minus_town_median", m)):
                h = ok & ~wet & (dv - sub >= 3); rec[tag] = round(float(h[ok].mean()), 3)
                if P:
                    q = ndimage.binary_dilation(h, np.ones((3, 3))); rec[tag + "_roads"] = round(sum(q[r, c] * x for r, c, x in P) / sum(x for *_, x in P), 3)
            out[f"{town} {day} vs {k}"] = rec; print(town, day, "vs", k, rec, flush=True)
Path("results/flood/phase1d/town_layer_reference.json").write_text(json.dumps(out, indent=1))
