"""Figures for the landslide journal paper. Writes to lspaper/latex/figures."""
import csv, json
from pathlib import Path
HERE = Path(__file__).resolve().parent           # paper/<paper>/analysis: inputs and outputs of these scripts
ROOT = Path(__file__).resolve().parents[3]       # repository root
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Patch
from matplotlib.lines import Line2D
from PIL import Image

OUT = str(ROOT / "results" / "landslide" / "figures") + "/"
LS = str(ROOT / "landslide-management-landsat-col-2") + "/"
MET = str(ROOT / "landslide-management-landsat-col-2" / "checkpoints") + "/"  # from release assets-v1 (SETUP.md)
INT = str(ROOT / "results" / "landslide" / "report_materials") + "/"  # TODO: not in the repo (report_materials_v2.zip 05_integration_routing)
WORK = str(HERE) + "/"

plt.rcParams.update({
    "font.family": "serif", "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "savefig.dpi": 300,
    "text.usetex": True, "text.latex.preamble": r"\usepackage{mathptmx}\usepackage[T1]{fontenc}",
})
BLUE, GREY, RED, DARK, ORANGE = "#1f5fa8", "#9a9a9a", "#c0392b", "#222222", "#d9822b"
TIER = {"Critical": "#7f0000", "High": "#d7301f", "Moderate": "#fc8d59", "Low": "#fdcc8a"}


def nice(eid):
    name, cc, yr = eid.rsplit("_", 2)
    special = {"kzn": "KwaZulu-Natal", "shore_rd": "Shore Rd", "langnu": "Lang Nu", "quangtri": "Quang Tri",
               "sanfelice": "San Felice", "kahramanmaras": "Kahramanmara\\c{s}", "yaan": "Ya'an",
               "petropolis": "Petr\\'opolis"}
    n = special.get(name, name.replace("_", " ").title())
    return f"{n} {yr}"


def training():
    hl = json.load(open(MET + "history_l4s.json"))
    he = json.load(open(MET + "history.json"))
    fig, (a, b) = plt.subplots(1, 2, figsize=(3.5, 1.65))
    ep = np.arange(1, len(hl) + 1)
    a.plot(ep, [h["train"]["f1"] * 100 for h in hl], color=DARK, lw=0.6, ls=":", label="Train F1", zorder=5)
    a.plot(ep, [h["val"]["f1"] * 100 for h in hl], color=BLUE, lw=1.3, label="Val F1")
    a.plot(ep, [h["val"]["iou"] * 100 for h in hl], color=BLUE, lw=0.9, ls="--", label="Val IoU")
    a.axvline(43, color=DARK, lw=0.5, alpha=0.5)
    a.scatter([43], [hl[42]["val"]["f1"] * 100], s=10, color=BLUE, zorder=4)
    a.set_ylim(20, 90); a.set_xlabel("Epoch"); a.set_ylabel("Score (\\%)")
    a.set_title("(a) Landslide4Sense", loc="left"); a.legend(frameon=False, loc="lower right", handlelength=1.6)
    ep = np.arange(1, len(he) + 1)
    b.plot(ep, [h["train"]["f1"] * 100 for h in he], color=GREY, lw=1.0, label="Train F1")
    b.plot(ep, [h["val"]["f1"] * 100 for h in he], color=ORANGE, lw=1.3, label="Val F1 (held-out events)")
    best = int(np.argmax([h["val"]["f1"] for h in he])) + 1
    b.axvline(best, color=DARK, lw=0.5, alpha=0.5)
    b.scatter([best], [he[best - 1]["val"]["f1"] * 100], s=10, color=ORANGE, zorder=4)
    b.set_ylim(0, 90); b.set_xlabel("Epoch")
    b.set_title("(b) Event model (pseudo-labels)", loc="left"); b.legend(frameon=False, loc="lower right", handlelength=1.6)
    fig.tight_layout(pad=0.3, w_pad=0.8)
    fig.savefig(OUT + "fig_training.pdf"); plt.close(fig)
    print("event best", best, he[best - 1]["val"])


def sweep():
    s = json.load(open(MET + "l4s_sweep.json"))["sweep"]
    t = [r["thr"] for r in s]
    fig, ax = plt.subplots(figsize=(3.5, 1.55))
    ax.plot(t, [r["p"] * 100 for r in s], color=GREY, lw=1, ls=":", marker="o", ms=2, label="Precision")
    ax.plot(t, [r["r"] * 100 for r in s], color=GREY, lw=1, ls="--", marker="o", ms=2, label="Recall")
    ax.plot(t, [r["f1"] * 100 for r in s], color=BLUE, lw=1.4, marker="o", ms=2.5, label="F1")
    i = int(np.argmax([r["f1"] for r in s]))
    ax.annotate(f"{s[i]['f1']*100:.1f}\\% at {s[i]['thr']:.2f}", (t[i], s[i]["f1"] * 100), xytext=(t[i] + 0.03, 62),
                fontsize=6.5, arrowprops=dict(arrowstyle="-", lw=0.5, color=DARK))
    ax.set_xlabel("Decision threshold"); ax.set_ylabel("Score (\\%)"); ax.set_ylim(50, 95)
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.12), columnspacing=1)
    ax.grid(axis="y", lw=0.3, color="#dddddd"); ax.set_axisbelow(True)
    fig.tight_layout(pad=0.3)
    fig.savefig(OUT + "fig_sweep.pdf"); plt.close(fig)


def events():
    st = {r["event_id"]: r for r in csv.DictReader(open(LS + "results/event_summary.csv"))}
    rl = {r["event_id"]: r for r in csv.DictReader(open(LS + "results/event_summary_relaxed.csv"))}
    ids = sorted(st, key=lambda k: (float(st[k]["total_area_km2"]), float(rl[k]["total_area_km2"])), reverse=True)
    fig, ax = plt.subplots(figsize=(7.16, 2.15))
    x = np.arange(len(ids))
    floor = 0.005
    for i, k in enumerate(ids):
        s, r = float(st[k]["total_area_km2"]), float(rl[k]["total_area_km2"])
        if s == 0 and r == 0:
            ax.scatter([i], [floor], marker="x", s=10, color=RED, lw=0.7, zorder=3)
            continue
        ax.plot([i, i], [max(s, floor), max(r, floor)], color=GREY, lw=0.8, zorder=1)
        ax.scatter([i], [r], s=12, color="white", edgecolor=DARK, lw=0.6, zorder=2)
        ax.scatter([i], [s], s=12, color=BLUE, zorder=3)
        ax.text(i, max(s, r) * 1.6, st[k]["n_polygons"], ha="center", fontsize=5.5, color=DARK)
    ax.set_yscale("log"); ax.set_ylim(0.004, 120)
    ax.set_xticks(x); ax.set_xticklabels([nice(k) for k in ids], rotation=60, ha="right", fontsize=6, rotation_mode="anchor")
    ax.set_xlim(-0.7, len(ids) - 0.3)
    ax.set_ylabel("Mapped area (km$^2$)")
    ax.scatter([], [], s=12, color=BLUE, label="Strict ensemble")
    ax.scatter([], [], s=12, color="white", edgecolor=DARK, lw=0.6, label="Relaxed ensemble")
    ax.scatter([], [], marker="x", s=10, color=RED, lw=0.7, label="No polygon")
    ax.legend(frameon=False, ncol=3, loc="upper right")
    ax.grid(axis="y", lw=0.3, color="#dddddd", which="major"); ax.set_axisbelow(True)
    fig.tight_layout(pad=0.3)
    fig.savefig(OUT + "fig_events.pdf"); plt.close(fig)


def ablation():
    a = json.load(open(WORK + "ls_ablation.json"))
    rows = [(k[3:], v) for k, v in a.items() if v["aware"]["routes"] or v["blind"]["routes"]]
    rows.sort(key=lambda kv: kv[1]["blind"]["km150"] - kv[1]["aware"]["km150"])
    fig, ax = plt.subplots(figsize=(3.5, 3.55))
    for i, (k, v) in enumerate(rows):
        A, B = v["aware"]["km150"], v["blind"]["km150"]
        ax.plot([A, B], [i, i], color=GREY, lw=1.1, zorder=1)
        ax.scatter([B], [i], s=13, color="white", edgecolor=DARK, lw=0.7, zorder=2)
        ax.scatter([A], [i], s=14, color=BLUE, zorder=3)
        if v["blind"]["cross"]:
            ax.text(1.02, i, f"{v['blind']['cross']}/{v['blind']['routes']}", va="center", ha="left", fontsize=6, color=RED, transform=ax.get_yaxis_transform())
    ax.set_yticks(range(len(rows))); ax.set_yticklabels([nice(k) for k, _ in rows], fontsize=6.5)
    ax.set_xlim(0, 7); ax.set_ylim(-0.7, len(rows) - 0.3)
    ax.set_xlabel("Route length within 150 m of mapped debris (km)")
    ax.text(1.05, len(rows) - 0.1, "blind routes\ncrossing", ha="center", va="bottom", fontsize=6, color=RED, transform=ax.get_yaxis_transform())
    ax.scatter([], [], s=14, color=BLUE, label="Debris-aware")
    ax.scatter([], [], s=13, color="white", edgecolor=DARK, lw=0.7, label="Debris-blind")
    ax.legend(frameon=False, loc="lower right", bbox_to_anchor=(1.0, 0.08))
    ax.grid(axis="x", lw=0.3, color="#dddddd"); ax.set_axisbelow(True)
    fig.tight_layout(pad=0.3)
    fig.subplots_adjust(right=0.9)
    fig.savefig(OUT + "fig_ablation.pdf"); plt.close(fig)


def scene_map(key, fname, view=None, km=1.0):
    d = json.load(open(WORK + "ls_maps.json"))[key]
    g = d["graph"]
    C = np.array(g["coords"])[:, ::-1]; ip = np.array(g["indptr"]); ind = np.array(g["indices"])
    segs = []
    for u in range(len(C)):
        for v in ind[ip[u]:ip[u + 1]]:
            if u < v:
                segs.append([C[u], C[v]])
    from matplotlib.collections import LineCollection
    W, S, E, N = view or d["aware"]["bbox"]
    lat0 = (S + N) / 2; kx = np.cos(np.radians(lat0))
    fig, axes = plt.subplots(1, 2, figsize=(7.16, 3.55))
    deb = np.array(d["debris"])
    for ax, mode, title in zip(axes, ("aware", "blind"), ("(a) Debris-aware routing", "(b) Debris-blind routing")):
        ax.add_collection(LineCollection(segs, colors="#c8c8c8", linewidths=0.35, zorder=1))
        for f in d["geojson"]["features"]:
            p = f["properties"]
            rings = f["geometry"]["coordinates"] if f["geometry"]["type"] == "Polygon" else [r[0] for r in f["geometry"]["coordinates"]]
            ring = np.array(rings[0])
            strict = p.get("variant") == "strict"
            ax.add_patch(Polygon(ring, closed=True, fc="#a0522d" if strict else "none", ec="#a0522d",
                                 alpha=0.8 if strict else 1, lw=0.6, ls="-" if strict else "--", zorder=2))
        for z in d[mode]["zones"]:
            pr = z["properties"]
            ax.text(pr["centroid_lon"], pr["centroid_lat"], str(pr["zone"] - 999), fontsize=6, ha="center", va="center",
                    zorder=7, bbox=dict(boxstyle="circle,pad=0.12", fc="white", ec=TIER[pr["tier"]], lw=0.8))
        for r in d[mode]["routes"]:
            c = np.array(r["c"])
            ax.plot(c[:, 0], c[:, 1], color=TIER[r["tier"]], lw=1.5, zorder=4, solid_capstyle="round")
            # where a route passes within 25 m of debris, mark it
            if len(deb):
                mx = 111320 * kx; my = 111320
                from scipy.spatial import cKDTree
                t = cKDTree(np.column_stack([deb[:, 0] * mx, deb[:, 1] * my]))
                dd = t.query(np.column_stack([c[:, 0] * mx, c[:, 1] * my]))[0]
                hit = c[dd < 25]
                if len(hit):
                    ax.scatter(hit[:, 0], hit[:, 1], s=9, marker="o", fc="none", ec="black", lw=0.6, zorder=6)
        sp = np.array([[s["lon"], s["lat"]] for s in d[mode]["safe"]])
        ax.scatter(sp[:, 0], sp[:, 1], marker="^", s=26, color="#1a9850", edgecolor="white", lw=0.5, zorder=6)
        ax.set_xlim(W, E); ax.set_ylim(S, N); ax.set_aspect(1 / kx)
        ax.set_title(title, loc="left")
        ax.set_xticks([]); ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(True); s.set_linewidth(0.5)
        dx = km / (111.32 * kx)
        x0, y0 = E - (E - W) * 0.05 - dx, S + (N - S) * 0.05
        ax.plot([x0, x0 + dx], [y0, y0], color="black", lw=1.5, zorder=8)
        ax.text(x0 + dx / 2, y0 + (N - S) * 0.015, f"{km:g} km", ha="center", fontsize=6.5, zorder=8)
    h = [Patch(fc="#a0522d", alpha=0.8, label="Slide (strict)"),
         Patch(fc="none", ec="#a0522d", ls="--", label="Slide (relaxed only)"),
         Line2D([], [], color=TIER["Critical"], lw=1.5, label="Route (tier colour)"),
         Line2D([], [], marker="o", mfc="none", mec="black", lw=0, ms=4, label="Route within 25 m of debris"),
         Line2D([], [], marker="^", color="#1a9850", lw=0, ms=5, label="Safe point")]
    fig.legend(handles=h, loc="lower center", ncol=5, frameon=False, bbox_to_anchor=(0.5, -0.01))
    fig.subplots_adjust(left=0.01, right=0.99, top=0.94, bottom=0.08, wspace=0.04)
    fig.savefig(OUT + fname); plt.close(fig)


def images():
    im = Image.open(INT + "figures/wayanad_runout_guard.png").convert("RGB")
    w, h = im.size
    im = im.crop((0, 58, w, h))
    im.save(OUT + "fig_runout.jpg", quality=90, optimize=True)
    im = Image.open(INT + "screenshots/03_landslide_wayanad_2024.png").convert("RGB")
    im = im.resize((2200, int(im.size[1] * 2200 / im.size[0])), Image.LANCZOS)
    im.save(OUT + "fig_app.jpg", quality=86, optimize=True)


if __name__ == "__main__":
    import sys
    which = sys.argv[1:] or ["training", "sweep", "events", "ablation", "map", "images"]
    if "training" in which: training()
    if "sweep" in which: sweep()
    if "events" in which: events()
    if "ablation" in which: ablation()
    if "map" in which: scene_map("ls_kavalappara_in_2019", "fig_kav_map.pdf", view=(76.203, 11.391, 76.279, 11.462), km=1.0)
    if "images" in which: images()
    print("done")
