#!/usr/bin/env python3
"""Flood probability, spread and calibration for an ensemble or MC dropout (plan 1b, step 1).

Members are the seeded checkpoints from train_cnn.py (--models a.pth b.pth c.pth:
a deep ensemble). With --mc K, each member is also run K times with its ASPP
dropout switched on (MC dropout; ResNet-34 U-Net only). One temperature is
fitted on the validation chips (calibration.fit_temperature), then the test and
Bolivia chips are scored with and without it: ECE, NLL, Brier, the reliability
table, pooled and per-chip mean IoU of the ensemble at probability 0.5, and the
mean member spread (standard deviation of the members' probabilities).

Usage (from flood-management/):
    python calibrate.py --models models/s0/best_model.pth models/s1/best_model.pth \
        models/s2/best_model.pth --tag ens3
    python calibrate.py --models models/s0/best_model.pth --mc 20 --tag mc20
Writes results/flood/calibration_<tag>.json and reliability_<tag>.csv (repo root).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import predict_cnn  # noqa: E402
import sen1floods11 as s1f  # noqa: E402
from calibration import Accumulator, ensemble_prob, fit_temperature  # noqa: E402
from seg_metrics import summarize  # noqa: E402
from common.runinfo import runinfo  # noqa: E402
from common.seeding import seed_everything  # noqa: E402


def enable_mc_dropout(model: torch.nn.Module) -> int:
    """Eval mode everywhere except dropout layers. Returns how many were switched on."""
    model.eval()
    n = 0
    for m in model.modules():
        if isinstance(m, (torch.nn.Dropout, torch.nn.Dropout2d, torch.nn.Dropout3d)):
            m.train()
            n += 1
    return n


@torch.no_grad()
def member_logits(models, x: torch.Tensor, mc: int = 0) -> np.ndarray:
    """(members * max(mc, 1), B, H, W) logits for one batch."""
    out = []
    for m in models:
        for _ in range(max(mc, 1)):
            out.append(m(x)[:, 0].float().cpu().numpy())
    return np.stack(out)


def load_members(paths, device, mc: int):
    models, in_ch = [], None
    for p in paths:
        m, arch, c, _ = predict_cnn.load_model(p, device)
        if in_ch is not None and c != in_ch:
            raise SystemExit("all members must use the same input channels")
        in_ch = c
        if mc:
            if enable_mc_dropout(m) == 0:
                raise SystemExit(f"{p} ({arch}) has no dropout layer; MC dropout needs resnet34")
        else:
            m.eval()
        models.append(m)
    return models, in_ch


def chips(data_dir: str, split: str, in_ch: int, batch_size: int):
    ds = s1f.Sen1Floods11Dataset(data_dir=data_dir, split=split, in_channels=in_ch,
                                 bolivia_in_train=False)
    dl = torch.utils.data.DataLoader(ds, batch_size=batch_size)
    i = 0
    for x, y, m in dl:
        for j in range(x.shape[0]):
            name = Path(ds.samples[i][0]).name.replace("_S1Hand.tif", "")
            yield name, x[j:j + 1], y[j, 0].numpy(), m[j, 0].numpy() > 0.5
            i += 1


def fit_on_val(models, data_dir, in_ch, mc, device, max_px, seed):
    rng = np.random.default_rng(seed)
    L, G = [], []
    for _, x, y, valid in chips(data_dir, "val", in_ch, 4):
        lg = member_logits(models, x.to(device), mc)[:, 0]
        L.append(lg[:, valid])
        G.append(y[valid] > 0.5)
    logits, gt = np.concatenate(L, axis=1), np.concatenate(G)
    if logits.shape[1] > max_px:
        keep = rng.choice(logits.shape[1], max_px, replace=False)
        logits, gt = logits[:, keep], gt[keep]
    return fit_temperature(logits, gt), int(logits.shape[1])


def score_split(models, data_dir, split, in_ch, mc, device, T):
    acc = {"raw": Accumulator(), "calibrated": Accumulator()}
    rows, spread_sum, n_px = {"raw": [], "calibrated": []}, 0.0, 0
    for name, x, y, valid in chips(data_dir, split, in_ch, 4):
        lg = member_logits(models, x.to(device), mc)[:, 0][:, valid]
        gt = y[valid] > 0.5
        spread_sum += float(np.std(1 / (1 + np.exp(-lg)), axis=0).sum()) if len(lg) > 1 else 0.0
        n_px += gt.size
        for key, t in (("raw", 1.0), ("calibrated", T)):
            p = ensemble_prob(lg, t)
            acc[key].update(p, gt)
            pred = p >= 0.5
            rows[key].append({"chip": name, "tp": int((pred & gt).sum()), "fp": int((pred & ~gt).sum()),
                              "fn": int((~pred & gt).sum()), "tn": int((~pred & ~gt).sum())})
    if not n_px:
        return None
    res = {"mean_member_std": spread_sum / n_px}
    for key in acc:
        res[key] = {**acc[key].result(), "seg": summarize(rows[key])}
    return res


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--models", nargs="+", required=True, help="checkpoints (ensemble members)")
    ap.add_argument("--mc", type=int, default=0, help="MC-dropout passes per member (0: off)")
    ap.add_argument("--data-dir", default="data/sen1floods11")
    ap.add_argument("--splits", nargs="+", default=["test", "bolivia"])
    ap.add_argument("--tag", default="ens")
    ap.add_argument("--max-val-px", type=int, default=2_000_000,
                    help="validation pixels sampled for the temperature fit")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out-dir", default=str(ROOT / "results" / "flood"))
    args = ap.parse_args(argv)

    seed_everything(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    models, in_ch = load_members(args.models, device, args.mc)
    T, n_fit = fit_on_val(models, args.data_dir, in_ch, args.mc, device, args.max_val_px, args.seed)
    print(f"temperature {T:.3f} (fitted on {n_fit:,} validation pixels)", flush=True)
    record = {"models": args.models, "mc": args.mc, "temperature": T, "val_pixels": n_fit}
    for split in args.splits:
        r = score_split(models, args.data_dir, split, in_ch, args.mc, device, T)
        if r is None:
            print(f"[{split}] no chips - skipped")
            continue
        record[split] = r
        for key in ("raw", "calibrated"):
            s = r[key]
            print(f"[{split}] {key:10s} ECE {s['ece']:.4f}  NLL {s['nll']:.4f}  Brier {s['brier']:.4f}  "
                  f"IoU {s['seg']['iou']:.4f}  per-chip {s['seg']['chip_mean_iou']:.4f}", flush=True)
    record["runinfo"] = runinfo(args)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"calibration_{args.tag}.json", "w") as f:
        json.dump(record, f, indent=2)
    with open(out / f"reliability_{args.tag}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["split", "version", "bin", "lo", "hi", "count",
                                          "mean_prob", "water_frac"])
        w.writeheader()
        for split in args.splits:
            for key in ("raw", "calibrated"):
                for row in record.get(split, {}).get(key, {}).get("reliability", []):
                    w.writerow({"split": split, "version": key, **row})
    print(f"Wrote {out}/calibration_{args.tag}.json and reliability_{args.tag}.csv")
    return record


if __name__ == "__main__":
    main()
