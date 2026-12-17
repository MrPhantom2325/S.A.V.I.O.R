"""Bootstrap confidence intervals for the routing results, resampling zones.

Reads the *_zones.csv files written by uncertain_routing_eval.py (one row per zone and
router, with fail_share over 200 held-out flood maps and reachable_share, the share of
those maps in which ANY road path to safety exists). For each router it reports, with
95% intervals from resampling zones with replacement:

  fail_routed   share of trips that hit water too deep, over the zones the router routes
  fail_common   the same over the zones every router routes (a fair paired comparison)
  cut_off       zones the router declares cut off
  false_cutoff  mean reachable_share of those cut-off zones (1 = a road was always open,
                so the cut-off call was wrong; 0 = it was right)
  reached       expected share of ALL zones a trip reaches safely (cut off counts as 0)
  stuck         expected share of ALL zones where the trip is sent and gets stuck

and paired differences risk_aware minus each other router.

Extra routers (e.g. risk_aware at other tau from *_zones_tau.csv) can be joined to a file
with "+": ZONES.csv+ZONES_tau.csv; every router named risk_aware* is compared with the others.

Usage: python bootstrap_ci.py ZONES.csv[+EXTRA.csv] [...] --out out.json
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

ROUTERS = ("shortest", "depth_aware", "expected", "risk_aware")


def load(path):
    global ROUTERS
    rows = [r for p in path.split("+") for r in csv.DictReader(open(p))]
    zones = sorted({int(r["zone"]) for r in rows})
    names = list(dict.fromkeys(r["router"] for r in rows))
    ROUTERS = tuple([k for k in names if not k.startswith("risk_aware")] +
                    [k for k in names if k.startswith("risk_aware")])
    z = {k: {} for k in ROUTERS}
    for r in rows:
        z[r["router"]][int(r["zone"])] = r
    n = len(zones)
    routed = np.array([[z[k][i]["status"] == "routed" for i in zones] for k in ROUTERS])
    fail = np.array([[float(z[k][i]["fail_share"]) if z[k][i]["status"] == "routed" else np.nan
                      for i in zones] for k in ROUTERS])
    reach = np.array([float(z[ROUTERS[0]][i].get("reachable_share") or np.nan) for i in zones])
    return n, routed, fail, reach


def metrics(routed, fail, reach):
    common = routed[[j for j, k in enumerate(ROUTERS) if "@" not in k and "+" not in k]].all(axis=0)
    out = {}
    for j, k in enumerate(ROUTERS):
        r, f = routed[j], fail[j]
        cut = ~r
        out[k] = {
            "fail_routed": float(np.nanmean(f[r])) if r.any() else np.nan,
            "fail_common": float(np.nanmean(f[common])) if common.any() else np.nan,
            "cut_off": float(cut.sum()),
            "false_cutoff": float(np.nanmean(reach[cut])) if cut.any() else np.nan,
            "reached": float(np.where(r, 1 - np.nan_to_num(f), 0).mean()),
            "stuck": float(np.where(r, np.nan_to_num(f), 0).mean()),
        }
    out["oracle_reachable"] = float(np.nanmean(reach))
    out["n_common"] = int(common.sum())
    for rk in [k for k in ROUTERS if k.startswith("risk_aware")]:
        for k in [k for k in ROUTERS if not k.startswith("risk_aware")]:
            for m in ("fail_common", "reached", "stuck"):
                out[f"diff_{m}_{rk}_minus_{k}"] = out[rk][m] - out[k][m]
    return out


def flat(d, pre=""):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from flat(v, pre + k + ".")
        else:
            yield pre + k, v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("zones", nargs="+")
    ap.add_argument("--b", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    res = {}
    for path in a.zones:
        n, routed, fail, reach = load(path)
        point = dict(flat(metrics(routed, fail, reach)))
        boot = {k: [] for k in point}
        for _ in range(a.b):
            idx = rng.integers(0, n, n)
            with np.errstate(all="ignore"):
                for k, v in flat(metrics(routed[:, idx], fail[:, idx], reach[idx])):
                    boot[k].append(v)
        name = Path(path.split("+")[0]).stem
        res[name] = {
            "n_zones": n,
            **{k: {"value": v, "ci95": [float(np.nanpercentile(boot[k], 2.5)),
                                         float(np.nanpercentile(boot[k], 97.5))]}
               for k, v in point.items()}}
        r = res[name]
        print(f"\n{name}  ({n} zones, {int(r['n_common']['value'])} routed by all, "
              f"oracle reachable {r['oracle_reachable']['value']:.2f})")
        for k in ROUTERS:
            s = "  ".join(f"{m} {r[k+'.'+m]['value']:.3f} [{r[k+'.'+m]['ci95'][0]:.3f},{r[k+'.'+m]['ci95'][1]:.3f}]"
                          for m in ("fail_routed", "fail_common", "reached", "stuck", "false_cutoff"))
            print(f"  {k:12s} cut {int(r[k+'.cut_off']['value']):3d}  {s}")
        for key in [k for k in r if k.startswith("diff_reached_")]:
            pair = key[len("diff_reached_"):]
            print(f"  {pair:36s} " + "  ".join(
                f"{m} {r[f'diff_{m}_{pair}']['value']:+.3f} "
                f"[{r[f'diff_{m}_{pair}']['ci95'][0]:+.3f},{r[f'diff_{m}_{pair}']['ci95'][1]:+.3f}]"
                for m in ("fail_common", "reached", "stuck")))
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
