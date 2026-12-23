"""Order Sentinel-1 burst coherence for the town flood test (ASF HyP3, free credits; login read from ~/.netrc by the library).

Rules fixed 23 Dec 2026, before any coherence was seen. Coherence loss in towns is an established flood signal (e.g. Chini et
al. 2019), so this is a better input, not a new method.
  pairs     12-day pairs, same orbit. before = the pair just before the flood, during = the pair ending in the flood scene.
            Silchar: 4-16 Jun and 16-28 Jun 2022. Tezpur (ASDMA: nobody affected): 12-24 Jun and 24 Jun - 6 Jul 2024.
            A dry-season pair at each town only describes which pixels are normally coherent.
  signal    drop = coherence before - coherence during, on built-up pixels (WorldCover 50) with before >= 0.3.
  cut-off   the drop that flags the same share of built-up Tezpur as the present layer does (1.8% at 3 dB).
  score     length share of the seven ASDMA-listed Silchar roads flagged, against the present layer's 63%; also either signal.
  adopt     only if the share is higher at the same 1.8% false alarms.
"""
import json
from pathlib import Path

import asf_search as asf
import hyp3_sdk

OUT = Path("datasets_used/03_flood_maps/town_coherence")
PAIRS = {("silchar", "before"): ("086059_IW3", "2022-06-04", "2022-06-16"), ("silchar", "during"): ("086059_IW3", "2022-06-16", "2022-06-28"),
         ("silchar", "dry"): ("086059_IW3", "2022-02-28", "2022-03-12"), ("tezpur", "before"): ("305161_IW1", "2024-06-12", "2024-06-24"),
         ("tezpur", "during"): ("305161_IW1", "2024-06-24", "2024-07-06"), ("tezpur", "dry"): ("305161_IW1", "2024-02-25", "2024-03-08"),
         # repeat from the other orbit (path 77), see REPEAT below
         ("silchar77", "dry"): ("164171_IW1", "2022-03-14", "2022-03-26"), ("silchar77", "before"): ("164171_IW1", "2022-06-06", "2022-06-18"),
         ("silchar77", "during"): ("164171_IW1", "2022-06-18", "2022-06-30"), ("silchar77", "after"): ("164171_IW1", "2022-06-30", "2022-07-12"),
         ("silchar77", "early"): ("164171_IW1", "2022-05-25", "2022-06-06")}
# REPEAT, rule written 23 Dec 21:40 before ordering: same built-up mask, same cut-off (0.2916, from Tezpur on another orbit), nothing re-set.
# The town flooded on the night of 19-20 June 2022. The signal is confirmed if the ASDMA road share for before-during is at least 30% and the
# control (dry-before) is at most 15%. "after" (before - after) only describes how it fades.

# SECOND REPEAT, written 23 Dec before "early" was ordered. REPEAT failed its rule, but its control was not clean: ASDMA's reports of 28-30 June say
# water stood in Silchar "from 18.06.2022", and the last "before" scene is 05:17 local time on 19 June. Clean version, same orbit, mask and cut-off:
#   control = dry - early (25 May - 6 Jun), at most 15% of the ASDMA roads;  flood = early - before (6-18 Jun, ends in the waterlogging), at least 30%.
# This is a second attempt after seeing the first, so even a pass is weaker evidence and must be reported together with the failed one.
# Known risk: Silchar was also flooded in mid-to-late May 2022, so "early" may hold leftover May water; that can only make the control look worse.


def burst(b, day):
    r = [x.properties["fileID"] for x in asf.search(dataset="SLC-BURST", fullBurstID=None, relativeBurstID=int(b[:6]), start=day + "T00:00:00Z",
                                                    end=day + "T23:59:59Z", polarization="VV") if b[-3:] in x.properties["fileID"]]
    assert len(r) == 1, (b, day, r)
    return r[0]


if __name__ == "__main__":
    f = OUT / "jobs.json"; done = json.loads(f.read_text()) if f.exists() else {}
    todo = {f"{t}_{w}": (burst(b, d1), burst(b, d2)) for (t, w), (b, d1, d2) in PAIRS.items() if f"{t}_{w}" not in done}
    hy = hyp3_sdk.HyP3()
    for k, (r, s) in todo.items():
        j = hy.submit_insar_isce_burst_job(granule1=r, granule2=s, name=f"town_{k}", apply_water_mask=False, looks="5x1").jobs[0]
        done[k] = dict(id=j.job_id, ref=r, sec=s); f.write_text(json.dumps(done, indent=1)); print(k, j.job_id, r, s)
