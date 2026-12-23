"""Does the 3 dB town layer react to town flooding or to any wet day? Silchar, all passes of town_layers.py.

The Bethkundi embankment broke on 19-20 June 2022 and ASDMA lists flooded town roads on 26-28 June, so 28 and 30 June are the flood
passes; 4, 6, 16 and 18 June are before the breach. Length share of the seven ASDMA roads flagged, and share of built-up land in the
town core (92.76-92.83 E, 24.79-24.85 N) flagged, per pass.
"""
import json
from pathlib import Path

import numpy as np
import rasterio
from scipy import ndimage
from town_coherence import roads

T = Path("datasets_used/03_flood_maps/town_layers"); out = {}
with rasterio.open("datasets_used/06_town_radar/dvv_silchar2022.tif") as d:
    built, tr0, sh0 = np.isfinite(d.read(1)), d.transform, d.shape
old = rasterio.open("results/flood/phase1d/urban_flood_silchar2022.tif").read(1)
for f in [None] + sorted(T.glob("silchar2022_*.tif")):
    if f is None:
        a, tr = old, tr0
    else:
        with rasterio.open(f) as d:
            a, tr = d.read(1), d.transform
    assert a.shape == sh0
    P = roads(tr); w = np.array([p[3] for p in P]); q = ndimage.binary_dilation(a == 1, np.ones((3, 3)))
    c0, r0 = ~tr * (92.76, 24.85); c1, r1 = ~tr * (92.83, 24.79); s = np.s_[int(r0):int(r1), int(c0):int(c1)]; ok = built[s] & (a[s] != 255)
    k = "28 June, original dry scene (12 Mar)" if f is None else f.stem[-8:]
    out[k] = dict(road_share=round(float(np.array([q[r, c] for r, c, *_ in P]) @ w / w.sum()), 3), core_share=round(float((a[s] == 1)[ok].mean()), 3)); print(k, out[k])
Path("results/flood/phase1d/town_layer_dates.json").write_text(json.dumps(out, indent=1))
