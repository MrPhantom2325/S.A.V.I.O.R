# Branches

`resubmission-v2` is the source of truth for both resubmissions (flood and landslide papers).
It starts from `feature/story-page` at `f2a1328`, the state of the first submission (tag `paper-v1-submitted`).
New work for the papers goes on `resubmission-v2` only.

| Branch | What it holds | Status |
|---|---|---|
| `resubmission-v2` (local, not yet pushed) | `feature/story-page` plus the Phase 0 set-up: licence, README, the honest L4S protocol, seeds and run records, locked environment, paper analysis scripts, tests, Colab runner. | **Source of truth.** |
| `feature/story-page` (local + origin) | Everything used for the first submission, plus the story website (`web/`, `story/`), the offline map caches and `SETUP.md`. | Frozen at tag `paper-v1-submitted`. |
| `main` (local + origin) | The flood model with the unit fix (`0e23f9a`) and flood-only routing. No landslide code. | Superseded by `feature/story-page`. |
| `origin/test/accuracy` | The ResNet-34 + ASPP training code before the unit fix; it trained `flood-management/best_model.pth`. | Archived as tag `archive/test-accuracy`. Owned by a teammate; not modified. |
| `origin/flood-management-uav` | The UAV (FloodNet) code and an older `landslide-management/` directory. Used by neither paper. | Archived as tag `archive/flood-management-uav`. Owned by a teammate; not modified. |
| `origin/landslide-management` | `landslide-management-landsat-col-2/` with later work: the honest L4S split (`8a7f6db`, ported to `resubmission-v2`), DeepUNet, Kodagu SAR, Landsat-5, Prithvi, Uttarakhand notebooks, LandSentry S2. | Archived as tag `archive/landslide-management`. Owned by a teammate; not modified. |
| `integration/landslide-uav` (local only) | The merge of both feature branches plus landslide routing and the 28 scenes. | Superseded: every paper file is identical in `feature/story-page`. |
| `backup/story-page-with-trailers` (local only) | A pre-rewrite copy of `feature/story-page`. | Safety net; can be deleted once `resubmission-v2` is pushed. |
| `remotes/gh/*` | Stale refs from a removed remote called `gh`. | Can be pruned. |

## Warning: faulty dB test on two branches

`origin/flood-management-uav` and `origin/landslide-management` still carry the faulty unit test at
`flood-management/sen1floods11.py:191` (`if np.any(band > 1.0)`, audit B2, G12). Flood inference run
from either branch reproduces the old 44 % IoU behaviour. **Do not run flood inference from them**;
use `resubmission-v2`, where `normalize_s1_band` tests `np.nanmin(band) >= 0.0`.
