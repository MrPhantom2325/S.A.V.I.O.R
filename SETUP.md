# Setting up on a new machine

Everything needed to run the S.A.V.I.O.R story site and the live API is in this branch
(`feature/story-page`), including the offline map tiles and the terrain caches. The files that are
too large for git (model weights, the story's source imagery) are assets of the GitHub release
**`assets-v1`**.

Tested with Node 26 and Python 3.9 on macOS.

## 1. Clone

```bash
git clone https://github.com/priyams179/major-project-bmsce.git
cd major-project-bmsce
git checkout feature/story-page
```

## 2. Large files from the release (optional for the site)

The website and the live API do **not** need these. Download them only to run or retrain the
models, or to rebuild the story data.

```bash
gh release download assets-v1 --repo priyams179/major-project-bmsce --dir .release
mv .release/best_model.pth .release/final_model.pth flood-management/
unzip -o .release/landslide-checkpoints.zip -d landslide-management-landsat-col-2/
unzip -o .release/story-cache.zip -d story/
rm -r .release
```

| Asset | Goes to | Used by |
|---|---|---|
| `best_model.pth`, `final_model.pth` | `flood-management/` | flood model inference and training (`predict_cnn.py`, `train_cnn.py`) |
| `landslide-checkpoints.zip` | `landslide-management-landsat-col-2/checkpoints/` | landslide model (`src/ensemble_infer.py`) |
| `story-cache.zip` | `story/.cache/` | `story/build_story_data.py` (Sentinel-1 chips and scenes; the built data is already in `story/data/`) |

## 3. Live API (Python)

```bash
cd Clustering
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd ..
Clustering/.venv/bin/python story/live_server.py      # http://127.0.0.1:5001
```

The old Integration UI is served at http://127.0.0.1:5001/ by the same server. The road graphs
(`Clustering/cache/graph_*.npz`) are rebuilt offline on first use from the `roads_*.json.gz` files in
git; the terrain tiles are in `Clustering/cache/dem/`.

For the flood model itself, also install `flood-management/requirements.txt` (PyTorch).

## 4. Story site (Node)

```bash
cd web
npm ci
npm run build        # also regenerates public/data and public/vendor
npm run serve        # http://localhost:3000
```

See `web/README.md` for the keys, the intro, the live beat and the sound, and `web/SOUND.md`.

## 5. Checks (optional)

```bash
cd web
npx playwright install chromium
node scripts/verify.mjs              # every beat, 3 sizes, offline, intro
node scripts/verify.mjs --live       # with the live API running
node scripts/scroll.mjs
```

## Not in git (regenerated)

`node_modules/`, `.venv/`, `web/.next/`, `web/out/`, `web/public/data/`, `web/public/vendor/`,
`Clustering/cache/graph_*.npz`, and the review recordings (`web/screenshots/videos/`, `audio/`).
