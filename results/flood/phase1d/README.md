# Phase 1d, flood: flooded streets in towns (option 4)

`paper/flood/analysis/urban_flood.py`: built-up pixels (ESA WorldCover 2021, class 50) whose
Sentinel-1 RTC VV backscatter rises by at least T dB from the dry to the flood scene (5x5 mean
in linear power), and that our map does not already call wet. T = 3 dB was fixed before any
validation; 2, 4 and 5 dB are the sensitivity check. Same scene pairs as the flood maps.

## Validation
Truth: ASDMA daily reports, 26-28 June 2022, list roads in Silchar town waterlogged
(Public School Road 1.5 m deep on 30 June). Seven are named in OpenStreetMap as of 28 June 2022:
Public School Road, Vivekananda Road, Asram Road, Church Road, NS Avenue, Ambika Patty,
Panchayat Road - Das Colony (`osm_named_roads_silchar_2022-06-28.json`, sampled every ~5 m,
a hit = flagged within one pixel). Control: Tezpur town (92.77-92.82 E, 26.61-26.65 N) on
6 July 2024, where ASDMA reported no one affected in Tezpur circle.

| | T = 2 dB | **3 dB** | 4 dB | 5 dB |
|---|---|---|---|---|
| ASDMA-flooded Silchar roads flagged (length share) | 79% | **63%** | 45% | 24% |
| NE flood map on the same roads (before this layer) | 0% | 0% | 0% | 0% |
| Tezpur town built-up flagged (false alarms) | 8.3% | **1.8%** | 0.4% | 0.2% |
| Silchar town core built-up flagged | 42% | 25% | 13% | 7% |

Median VV change on built-up pixels: Silchar +1.45 dB, Assam box +0.33 dB, the seven
ASDMA roads +2.88 dB.
