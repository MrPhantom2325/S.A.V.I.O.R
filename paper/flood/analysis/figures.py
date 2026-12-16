"""Figures for the flood journal paper. Run from anywhere; writes to paper/latex/figures."""
import csv, json, gzip
from pathlib import Path
HERE = Path(__file__).resolve().parent           # paper/<paper>/analysis: inputs and outputs of these scripts
ROOT = Path(__file__).resolve().parents[3]       # repository root
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Polygon
from PIL import Image

OUT = str(ROOT / "results" / "flood" / "figures") + "/"
REPO = str(ROOT) + "/"
MAT = str(ROOT / "story" / "audit" / "sources") + "/"  # repo copy of the report-materials CSVs
WORK = str(HERE) + "/"

for f in font_manager.findSystemFonts():
    if "texgyretermes" in f:
        font_manager.fontManager.addfont(f)
plt.rcParams.update({
    "font.family": "serif", "font.serif": ["TeX Gyre Termes", "DejaVu Serif"],
    "mathtext.fontset": "stix", "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "savefig.dpi": 300,
    "text.usetex": True, "text.latex.preamble": r"\usepackage{mathptmx}\usepackage[T1]{fontenc}",
})
if __import__("os").environ.get("FIG_NO_TEX"):          # preview without a LaTeX install
    plt.rcParams.update({"text.usetex": False, "font.family": "serif"})
BLUE, GREY, RED, DARK = "#1f5fa8", "#9a9a9a", "#c0392b", "#222222"
TIER = {"Critical": "#7f0000", "High": "#d7301f", "Moderate": "#fc8d59", "Low": "#fdcc8a"}


def training():
    h = json.load(open(REPO + "flood-management/training_history.json"))
    ep = np.arange(1, len(h["train_loss"]) + 1)
    best = int(np.argmax(h["val_iou"])) + 1
    fig, (a, b) = plt.subplots(1, 2, figsize=(3.5, 1.55))
    a.plot(ep, h["train_loss"], color=GREY, lw=1.2, label="Train")
    a.plot(ep, h["val_loss"], color=BLUE, lw=1.2, label="Validation")
    a.set_xlabel("Epoch"); a.set_ylabel("Focal Tversky loss"); a.legend(frameon=False, loc="upper right")
    a.set_title("(a) Loss", loc="left")
    b.plot(ep, np.array(h["val_recall"]) * 100, color=GREY, lw=1, ls="--", label="Recall")
    b.plot(ep, np.array(h["val_precision"]) * 100, color=GREY, lw=1, ls=":", label="Precision")
    b.plot(ep, np.array(h["val_iou"]) * 100, color=BLUE, lw=1.4, label="IoU")
    b.axvline(best, color=DARK, lw=0.5, ls="-", alpha=0.5)
    b.scatter([best], [h["val_iou"][best - 1] * 100], s=10, color=BLUE, zorder=4)
    b.set_ylim(0, 90); b.set_xlabel("Epoch"); b.set_ylabel("Validation score (\\%)")
    b.legend(frameon=False, loc="lower right", bbox_to_anchor=(0.97, 0.02), ncol=1, handlelength=1.8)
    b.set_title("(b) Validation metrics", loc="left")
    for ax in (a, b):
        ax.set_xticks([1, 5, 10, 15, 20, 25])
    fig.tight_layout(pad=0.3, w_pad=0.8)
    fig.savefig(OUT + "fig_training.pdf"); plt.close(fig)


def regions():
    rows = list(csv.DictReader(open(MAT + "global_test_set_evaluation.csv")))
    old = {r["region"]: r for r in rows if r["normalisation"] == "old"}
    new = {r["region"]: r for r in rows if r["normalisation"] == "fixed"}
    regs = [k for k in old if k != "ALL"]
    regs.sort(key=lambda k: float(new[k]["iou"]) - float(old[k]["iou"]))
    order = regs + ["ALL"]
    fig, ax = plt.subplots(figsize=(3.5, 2.55))
    for i, k in enumerate(order):
        o, n = float(old[k]["iou"]), float(new[k]["iou"])
        worse = n < o - 1e-9
        ax.plot([o, n], [i, i], color=GREY, lw=1.2, zorder=1)
        ax.scatter([o], [i], s=14, color="white", edgecolor=DARK, lw=0.7, zorder=2)
        ax.scatter([n], [i], s=16, color=RED if worse else BLUE, zorder=3)
        ax.text(1.03, i, f"{n - o:+.2f}", va="center", ha="left", fontsize=6.5,
                color=RED if worse else DARK, transform=ax.get_yaxis_transform())
    labels = [("All 90 chips" if k == "ALL" else k.replace("-", " ")) + f" ({old[k]['chips']})" for k in order]
    ax.set_yticks(range(len(order))); ax.set_yticklabels(labels)
    ax.get_yticklabels()[-1].set_fontweight("bold")
    ax.axhline(len(order) - 1.5, color=GREY, lw=0.4)
    ax.set_xlim(0, 1); ax.set_xlabel("IoU on Sen1Floods11 test chips")
    ax.scatter([], [], s=14, color="white", edgecolor=DARK, lw=0.7, label="Original normalisation")
    ax.scatter([], [], s=16, color=BLUE, label="Corrected normalisation")
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=2, columnspacing=1, handletextpad=0.3)
    ax.grid(axis="x", lw=0.3, color="#dddddd"); ax.set_axisbelow(True)
    fig.tight_layout(pad=0.3)
    fig.subplots_adjust(right=0.88)
    fig.savefig(OUT + "fig_regions.pdf"); plt.close(fig)


def chips():
    titles = ["Sentinel-1 VV", "Sentinel-1 VH", "Hand label", "Predicted water probability"]
    rows = [("usa", "(a) USA, chip 905409 (IoU 91.9\\%)"), ("india", "(b) India, chip 900498 (IoU 74.0\\%)")]
    fig, axes = plt.subplots(2, 4, figsize=(7.16, 3.75))
    for r, (tag, rl) in enumerate(rows):
        for c in range(4):
            ax = axes[r, c]
            ax.imshow(Image.open(WORK + f"prev/{tag}_{c}.png"))
            ax.set_xticks([]); ax.set_yticks([])
            for s in ax.spines.values():
                s.set_visible(False)
            if r == 0:
                ax.set_title(titles[c])
        axes[r, 0].set_ylabel(rl, fontsize=7.5)
    fig.tight_layout(pad=0.3, h_pad=0.6, w_pad=0.4)
    fig.savefig(OUT + "fig_chips.pdf"); plt.close(fig)


def assam_scene():
    im = Image.open(REPO + "flood-management/figures/assam_2024_resnet34_response.png").convert("RGB")
    w = 2600
    im = im.resize((w, int(im.size[1] * w / im.size[0])), Image.LANCZOS)
    im.save(OUT + "fig_assam_scene.jpg", quality=88, optimize=True)


def assam_routing():
    run = json.load(open(WORK + "flood_runs.json"))["sar_assam_model"]
    meta = run["city"]
    W, S, E, N = meta["bbox"]
    lat0 = (S + N) / 2
    kx = np.cos(np.radians(lat0))
    fig, ax = plt.subplots(figsize=(3.5, 3.9))
    # roads from the cached OpenStreetMap extract
    osm = json.load(open(REPO + "Clustering/cache/roads_sar_assam_model.json"))
    nodes = {e["id"]: (e["lon"], e["lat"]) for e in osm["elements"] if e["type"] == "node"}
    for e in osm["elements"]:
        if e["type"] == "way":
            pts = np.array([nodes[n] for n in e["nodes"] if n in nodes])
            if len(pts) > 1:
                major = e.get("tags", {}).get("highway", "") in ("trunk", "primary", "secondary", "motorway")
                ax.plot(pts[:, 0], pts[:, 1], color="#bdbdbd" if not major else "#8c8c8c",
                        lw=0.35 if not major else 0.8, zorder=1)
    # the model's flood overlay
    ov = np.asarray(Image.open(REPO + "Clustering/scenes/sar_assam_model.png").convert("RGBA")).astype(float) / 255
    ax.imshow(ov, extent=(W, E, S, N), zorder=2, alpha=0.55, interpolation="nearest")
    # exposed marks by depth
    pts = [(f["geometry"]["coordinates"], f["properties"]) for f in run["marks"]["features"]]
    xy = np.array([p[0] for p in pts]); dep = np.array([p[1]["depth_cm"] for p in pts])
    sc = ax.scatter(xy[:, 0], xy[:, 1], c=np.clip(dep, 0, 300), cmap="Blues", vmin=0, vmax=300, s=5,
                    edgecolor="#08306b", lw=0.2, zorder=4)
    # zones
    for z in run["zones"]["features"]:
        p = z["properties"]
        ring = np.array(z["geometry"]["coordinates"][0])
        ax.add_patch(Polygon(ring, closed=True, fc=TIER[p["tier"]], ec=TIER[p["tier"]], alpha=0.35, lw=0.8, zorder=3))
        ax.text(p["centroid_lon"], p["centroid_lat"], str(p["zone"]), fontsize=6, ha="center", va="center",
                color="black", fontweight="bold", zorder=7,
                bbox=dict(boxstyle="circle,pad=0.12", fc="white", ec=TIER[p["tier"]], lw=0.8))
    for r in run["routes"]["features"]:
        c = np.array(r["geometry"]["coordinates"])
        ax.plot(c[:, 0], c[:, 1], color=TIER[r["properties"]["tier"]], lw=1.3, zorder=5)
    sp = np.array([[s["lon"], s["lat"]] for s in meta["safe_points"]])
    ax.scatter(sp[:, 0], sp[:, 1], marker="^", s=26, color="#1a9850", edgecolor="white", lw=0.5, zorder=6)
    # cosmetics
    W, S, E, N = 92.835, 26.488, 93.030, 26.745
    ax.set_xlim(W, E); ax.set_ylim(S, N); ax.set_aspect(1 / kx)
    ax.set_xticks([92.85, 92.90, 92.95, 93.00]); ax.set_yticks([26.50, 26.55, 26.60, 26.65, 26.70])
    ax.set_xticklabels([f"{v:.2f}$^\\circ$E" for v in ax.get_xticks()]); ax.set_yticklabels([f"{v:.2f}$^\\circ$N" for v in ax.get_yticks()])
    for s in ("top", "right"):
        ax.spines[s].set_visible(True)
    km = 2.0; dx = km / (111.32 * kx)
    x0, y0 = E - 0.012 - dx, N - 0.016
    ax.plot([x0, x0 + dx], [y0, y0], color="black", lw=1.5, zorder=8)
    ax.text(x0 + dx / 2, y0 + 0.004, "2 km", ha="center", fontsize=6.5, zorder=8)
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    h = [Patch(fc=TIER[t], alpha=0.6, label=t + " zone") for t in TIER] + \
        [Patch(fc="#9ecae1", alpha=0.7, label="Mapped water"),
         Line2D([], [], color=DARK, lw=1.3, label="Route (tier colour)"),
         Line2D([], [], marker="^", color="#1a9850", lw=0, ms=5, label="Safe point")]
    ax.legend(handles=h, frameon=True, framealpha=0.92, edgecolor="none", loc="upper left", fontsize=6, ncol=1,
              handlelength=1.2, borderpad=0.3)
    cb = fig.colorbar(sc, ax=ax, fraction=0.04, pad=0.02)
    cb.set_label("Estimated depth (cm)", fontsize=7); cb.ax.tick_params(labelsize=6)
    fig.tight_layout(pad=0.3)
    fig.savefig(OUT + "fig_assam_routing.pdf"); plt.close(fig)


def reliability():
    """Reliability diagram (plan 1b): water fraction against mean predicted probability
    per bin, Sen1Floods11 test and Bolivia; Phase 1 ensemble before and after temperature
    scaling, and the North-East fine-tuned ensemble after it."""
    def load(path):
        out = {}
        for r in csv.DictReader(open(path)):
            out.setdefault((r["split"], r["version"]), []).append(r)
        return out
    p1 = load(REPO + "results/flood/phase1/reliability_ens5.csv")
    ne = load(REPO + "results/flood/phase1b/reliability_ne_ens5.csv")
    t1 = json.load(open(REPO + "results/flood/phase1/calibration_ens5.json"))
    tn = json.load(open(REPO + "results/flood/phase1b/calibration_ne_ens5.json"))
    lines = [(p1, "raw", GREY, "--", "Phase 1 ensemble, raw", t1),
             (p1, "calibrated", BLUE, "-", f"Phase 1, $T$={t1['temperature']:.2f}", t1),
             (ne, "calibrated", RED, "-", f"North-East fine-tuned, $T$={tn['temperature']:.2f}", tn)]
    fig, axes = plt.subplots(1, 2, figsize=(3.5, 2.0), sharey=True)
    for ax, split, title in zip(axes, ("test", "bolivia"), ("Sen1Floods11 test", "Bolivia (held out)")):
        ax.plot([0, 1], [0, 1], color=DARK, lw=0.5, ls=":")
        for tab, ver, col, ls, lab, cal in lines:
            rows = [r for r in tab.get((split, ver), []) if int(r["count"]) >= 1000]
            x = [float(r["mean_prob"]) for r in rows]; y = [float(r["water_frac"]) for r in rows]
            ece = cal[split][ver]["ece"]
            ax.plot(x, y, color=col, ls=ls, lw=1.0, marker="o", ms=1.8, label=f"{lab} (ECE {ece:.3f})")
        ax.set_title(title); ax.set_xlabel("Mean predicted probability")
        ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.set_aspect("equal")
        ax.set_xticks([0, 0.5, 1]); ax.set_yticks([0, 0.5, 1])
    axes[0].set_ylabel("Observed water fraction")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, [x.split(" (ECE")[0] for x in l], loc="upper center", ncol=2, frameon=False,
               fontsize=5.5, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(pad=0.3, w_pad=0.6)
    for ext in ("pdf", "png"):
        fig.savefig(OUT + f"fig_reliability.{ext}", bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)


if __name__ == "__main__":
    import sys, os
    os.makedirs(OUT, exist_ok=True)
    figs = {f.__name__: f for f in (training, regions, chips, assam_scene, assam_routing, reliability)}
    for name in (sys.argv[1:] or figs):
        figs[name]()
    print("done")
