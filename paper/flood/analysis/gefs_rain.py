"""Rain forecast as issued on the day of each Sentinel-1 pass (NOAA GEFS ensemble mean, noaa-gefs-pds, 00 UTC run of the pass day, 0.5 degree).

Every pass is later than about 11:30 UTC, when the 00 UTC run was already out, so nothing here was unknown on the day. Per pair: forecast rain (mm) from the pass to the next pass,
over the first 3 days, the wettest 24 h, and soil wetness at the start, as the mean over the event's rain points (area and upstream), and at the area itself.
"""
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, "paper/flood/analysis")
import next_pass_model as m  # noqa: E402

B = "https://noaa-gefs-pds.s3.amazonaws.com/"; OUT = Path("datasets_used/03_flood_maps/gefs_rain.json"); C = Path("datasets_used/03_flood_maps/gefs_cache"); C.mkdir(exist_ok=True)


def get(day, fh, var):
    f = C / f"{day}_{fh:03d}_{var}.grib2"
    if not f.exists():
        u = f"{B}gefs.{day}/00/atmos/pgrb2ap5/geavg.t00z.pgrb2a.0p50.f{fh:03d}"
        for k in range(4):
            try:
                L = urllib.request.urlopen(u + ".idx", timeout=40).read().decode().splitlines(); i = next(n for n, x in enumerate(L) if f":{var}:" in x)
                a = int(L[i].split(":")[1]); b = int(L[i + 1].split(":")[1]) - 1 if i + 1 < len(L) else ""
                f.write_bytes(urllib.request.urlopen(urllib.request.Request(u, headers={"Range": f"bytes={a}-{b}"}), timeout=40).read()); break
            except Exception as e:
                if k == 3:
                    raise RuntimeError(f"{u} {var} {e}")
    return f


def val(f, pts):
    import cfgrib
    d = cfgrib.open_dataset(str(f), backend_kwargs=dict(indexpath="")); v = d[list(d.data_vars)[0]]
    return np.array([float(v.interp(latitude=a, longitude=o % 360)) for a, o in pts])


if __name__ == "__main__":
    P = json.loads(OUT.read_text()) if OUT.exists() else {}
    for ev in m.EV:
        pts = m.base(ev)[4]
        if ev == "cachar_jun2022_district":
            continue
        ps = m.passes(ev)
        if pts is None:
            pts = m.EV["silchar2022"][4]
        for (da, pa, _), (db, _, _) in zip(ps, ps[1:]):
            if f"{ev}_{da}_{db}" in P:
                continue
            h0 = int(Path(pa).name.split("_")[4][9:11]); gap = (m.dt.datetime.strptime(db, "%Y%m%d") - m.dt.datetime.strptime(da, "%Y%m%d")).days
            s = 12 if h0 < 18 else 24; H = [h for h in range(s + 6, s + gap * 24 + 1, 6) if h <= 384]
            with ThreadPoolExecutor(12) as ex:
                fs = list(ex.map(lambda h: get(da, h, "APCP"), H))
            R = np.stack([val(f, pts) for f in fs]); a = R.mean(1); roll = [a[i:i + 4].sum() for i in range(max(len(a) - 3, 1))]
            try:
                soil = float(np.nanmean(val(get(da, 3, "SOILW"), pts)))
            except Exception:
                soil = None
            P[f"{ev}_{da}_{db}"] = dict(fc_total=float(a.sum()), fc_3d=float(a[:12].sum()), fc_max24=float(max(roll)), fc_here=float(R[:, 0].sum()), soil=soil); OUT.write_text(json.dumps(P, indent=1))
            print(ev, da, db, P[f"{ev}_{da}_{db}"], flush=True)
