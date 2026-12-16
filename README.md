# S.A.V.I.O.R: satellite disaster mapping and evacuation routing

This repository holds the code behind two research papers, plus the story website that presents them.

1. **Flood paper.** Flood mapping from Sentinel-1 SAR with a ResNet-34 U-Net trained on Sen1Floods11,
   then priority zones and depth-aware evacuation routing on OpenStreetMap roads.
2. **Landslide paper.** Weakly supervised bi-temporal Landsat landslide mapping with a Siamese U-Net
   (39 events; Landslide4Sense as a human-labelled benchmark), then debris-aware evacuation routing.

Authors: Shriyans Nayak, Priyam Sarkar, Chethana V and Riya Kumari (Department of Machine Learning, B.M.S. College
of Engineering, Bengaluru). To cite the code, see [CITATION.cff](CITATION.cff).

The resubmission work happens on the branch `resubmission-v2`; see [docs/BRANCHES.md](docs/BRANCHES.md).

## Entry points

| Paper | Part | Where |
|---|---|---|
| Flood | Segmentation model (data download, training, inference) | [`flood-management/`](flood-management/) (`sen1floods11.py`, `train_cnn.py`, `predict_cnn.py`) |
| Flood | Test-set evaluation (Table II) | `flood-management/eval_test.py` |
| Flood | Zoning and routing | [`Clustering/routing.py`](Clustering/routing.py), `Clustering/flood_zones.py`, `Clustering/sar_scenes.py` |
| Landslide | Mapping model (labels, training, inference, geocoding, L4S benchmark) | [`landslide-management-landsat-col-2/`](landslide-management-landsat-col-2/) (`main.py`, `src/`) |
| Landslide | Debris-aware routing | [`Clustering/landslides.py`](Clustering/landslides.py) with `Clustering/routing.py` |
| Both | Paper tables and figures | `paper/flood/analysis/`, `paper/landslide/analysis/`, and `make paper1` / `make paper2` |
| Both | Routing reproduction scripts | `story/audit/*_repro.py` (`make repro-routing`) |

## Model weights

The weights are too large for git. They are assets of the GitHub release `assets-v1`;
[SETUP.md](SETUP.md) shows how to download them and where each file goes
(`flood-management/best_model.pth` for the flood model).

## North-East India flood chips

The fine-tuning dataset for the North-East flood model (638 real Sentinel-1 chips labelled with
Copernicus GFM observed water, 2020-2023) is the GitHub release `ne_chips_v1` (527 MB):

```bash
gh release download ne_chips_v1 -R MrPhantom2325/S.A.V.I.O.R -D flood-management/data
unzip flood-management/data/ne_chips_v1.zip -d flood-management/data   # -> flood-management/data/ne_chips_v1/<year>/
```

Train with `train_cnn.py --ne-chips flood-management/data/ne_chips_v1`. The release notes describe
the format; `flood-management/build_ne_chips.py` rebuilds it from scratch. Results are in
[`results/flood/phase1b/`](results/flood/phase1b/).

## Environment and tests

One Python version (3.12) and one locked environment (`pyproject.toml`, `uv.lock`), managed by [uv](https://docs.astral.sh/uv/):

```bash
uv sync --group dev --group routing      # add --group flood / --group landslide as needed
uv run pytest -q
```

The pinned `requirements.txt` files in each folder are exports of the same lock, for `pip install -r`
on Colab. See [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md). A Colab runner for the GPU training jobs is in
`notebooks/colab_runner.ipynb`; pin Colab to runtime version 2026.07 (Python 3.12).

## Demo scenes

`Clustering/cities.py` serves three extra scenes, **NYC, Chennai and Cuttack**. They use synthetic
ground elevation and simulated floods, are for demonstration only, and are used in **neither paper**.

## Licence

MIT; see [LICENSE](LICENSE).
