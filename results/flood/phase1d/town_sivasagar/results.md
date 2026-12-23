# Sivasagar town, 27 July 2026: official road closures (second town beside Silchar)

108 town start points to the nearest of 7 OSM hospitals. Planning uses our 27 July flood map only. Closures: ASDMA road tables of 25 and 26 July 2026,
23 entries inside the town box, 22 matched to an OSM road (Julagaon Ali is 48 m from any road, over the 40 m limit). Rules: protocol.md, written before the run.

Main closure (within 100 m of each reported point, or the whole road when the OSM name matches; 7.1 km):

| router | 60 cm: routed / use a listed road | still routed once told | extra km, median / max | 30 cm: routed / use |
|---|---|---|---|---|
| shortest | 108 / 27 (25%) | 23 | 0.62 / 6.54 | 108 / 27 (25%) |
| depth only | 91 / 31 (34%) | 26 | 0.11 / 2.17 | 82 / 25 (30%) |
| expected depth | 92 / 30 (33%) | 25 | 0.16 / 2.17 | 56 / 21 (38%) |
| safety margin | 50 / 20 (40%) | 16 | 1.10 / 3.79 | 40 / 17 (42%) |
| ours | 57 / 23 (40%) | 19 | 1.03 / 3.79 | 42 / 17 (40%) |

Wider closure (whole matched road for every entry, 28.9 km): ours at 60 cm 57 / 49 (86%), 29 still routed, 1.55 / 3.69 km. This is an upper bound:
it shuts long through roads because of one reported point. The answer depends strongly on how much of each road was really closed.

Our map marks 45% of the main closure length as wet, so it sees part of this water, but no flood-aware router avoids the listed roads.
Limits: one town, closures incomplete (AT Road wards 10 and 12, Lachit Nagar Road and Julagaon Ali left out), reports are one to two days older than
the map so some streets may have drained, depth on these roads unknown. Descriptive only; avoiding a road one was told about is not skill.

## Radar coherence test: failed on both paths (`coherence.json`)

| Path | control, before the flood (must be at most 15%) | flood (must be at least 30%) | result |
|---|---|---|---|
| 70 (flood image 22 July) | 3.0% | 8.2% | fail |
| 143 (flood image 27 July) | 0.7% | 8.0% | fail |

Share of listed road length marked. Rules and cut-off were fixed in protocol.md before the data were read. No missing data in the town.
Few false alarms, but it misses about 92% of the listed road length. The mask is not the reason: 74% of the road points lie in or beside built-up
land, and dropping the mask gives only 11% (checked after the result, does not change the verdict).
Possible reasons, not tested: shallow or short street flooding, the 20 m pixel, or water gone by 27 July. The 22 July image is one of ASDMA's flood days,
but the road list dates from 25 and 26 July, so the listed roads may not all have been under water when either image was taken.
Conclusion: the Silchar coherence signal does not repeat in Sivasagar. No town flood layer is claimed here and none was used in routing.
