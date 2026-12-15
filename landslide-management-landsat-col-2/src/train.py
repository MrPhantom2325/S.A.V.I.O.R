"""Training loop for Siamese U-Net landslide model."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from .dataset import LandslidePairs, list_events, split_events
from .model import DiceBCELoss, SiameseUNet, metrics

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for common/
from common.runinfo import runinfo  # noqa: E402
from common.seeding import (  # noqa: E402
    make_generator, rng_state, seed_everything, set_rng_state, worker_init_fn,
)

CKPT_DIR = Path("checkpoints")


def train(
    epochs: int = 50,
    batch_size: int = 16,
    lr: float = 3e-4,
    patch: int = 128,
    stride: int = 64,
    base: int = 64,
    num_workers: int = 4,
    seed: int = 42,
    ckpt_dir: Path | str = CKPT_DIR,
    resume: Path | str | None = None,
    args: dict | None = None,
) -> Path:
    seed_everything(seed)
    ckpt_dir = Path(ckpt_dir)
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    run = runinfo(args if args is not None else dict(
        epochs=epochs, batch_size=batch_size, lr=lr, patch=patch, stride=stride,
        base=base, num_workers=num_workers, seed=seed, ckpt_dir=str(ckpt_dir),
        resume=None if resume is None else str(resume)))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}")

    events = list_events()
    train_ev, val_ev = split_events(events, val_frac=0.2, seed=seed)
    print(f"Train events ({len(train_ev)}): {train_ev}")
    print(f"Val events ({len(val_ev)}): {val_ev}")

    train_ds = LandslidePairs(train_ev, patch, stride, augment=True)
    val_ds = LandslidePairs(val_ev, patch, stride, augment=False)

    loader_gen = make_generator(seed)
    train_dl = DataLoader(train_ds, batch_size, shuffle=True,
                          num_workers=num_workers, pin_memory=True, drop_last=True,
                          worker_init_fn=worker_init_fn, generator=loader_gen)
    val_dl = DataLoader(val_ds, batch_size, shuffle=False,
                        num_workers=num_workers, pin_memory=True,
                        worker_init_fn=worker_init_fn, generator=make_generator(seed))

    in_ch = int(train_ds[0]["x"].shape[0])
    model = SiameseUNet(in_ch=in_ch, base=base).to(device)
    print(f"Model input channels: {in_ch}")
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    criterion = DiceBCELoss(pos_weight=5.0)

    best_f1 = 0.0
    best_epoch = None
    best_path = ckpt_dir / "best.pt"
    history = []
    start_ep = 1
    if resume:
        st = torch.load(resume, map_location=device, weights_only=False)
        model.load_state_dict(st["model"])
        opt.load_state_dict(st["optimizer"])
        sched.load_state_dict(st["scheduler"])
        best_f1, best_epoch = st["best_f1"], st.get("best_epoch")
        history = st["history"]
        set_rng_state(st["rng"], loader_gen)
        start_ep = st["epoch"] + 1
        print(f"Resumed from {resume}: epoch {st['epoch']} done, best val F1 {best_f1:.3f}")

    for ep in range(start_ep, epochs + 1):
        t0 = time.time()
        model.train()
        tr_loss, tr_m = 0.0, []
        for batch in train_dl:
            x = batch["x"].to(device)
            y = batch["y"].to(device)
            v = batch["valid"].to(device)
            # Skip batches with no valid pixels or no signal.
            if v.sum() < 100:
                continue
            opt.zero_grad()
            logits = model(x)
            loss = criterion(logits, y, v)
            if not torch.isfinite(loss):
                continue
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            tr_loss += loss.item()
            tr_m.append(metrics(logits.detach(), y, v))
        sched.step()

        model.eval()
        va_loss, va_m = 0.0, []
        with torch.no_grad():
            for batch in val_dl:
                x = batch["x"].to(device)
                y = batch["y"].to(device)
                v = batch["valid"].to(device)
                logits = model(x)
                va_loss += criterion(logits, y, v).item()
                va_m.append(metrics(logits, y, v))

        def avg(ms, key):
            # Aggregate from summed confusion counts for stable F1.
            tp = sum(m["tp"] for m in ms)
            fp = sum(m["fp"] for m in ms)
            fn = sum(m["fn"] for m in ms)
            tn = sum(m["tn"] for m in ms)
            prec = tp / (tp + fp + 1e-6)
            rec = tp / (tp + fn + 1e-6)
            f1 = 2 * prec * rec / (prec + rec + 1e-6)
            iou = tp / (tp + fp + fn + 1e-6)
            acc = (tp + tn) / (tp + tn + fp + fn + 1e-6)
            return {"precision": prec, "recall": rec, "f1": f1, "iou": iou, "acc": acc}

        tr_s = avg(tr_m, "train")
        va_s = avg(va_m, "val")
        n_tr = len(train_ds)
        n_va = len(val_ds)
        dt = time.time() - t0
        print(
            f"Epoch {ep:02d}/{epochs} ({dt:.0f}s) "
            f"loss {tr_loss/max(len(train_dl),1):.4f}/{va_loss/max(len(val_dl),1):.4f} "
            f"| train F1 {tr_s['f1']:.3f} | val F1 {va_s['f1']:.3f} "
            f"P {va_s['precision']:.3f} R {va_s['recall']:.3f} IoU {va_s['iou']:.3f}"
        )
        history.append({"epoch": ep, "train": tr_s, "val": va_s})

        if va_s["f1"] > best_f1:
            best_f1 = va_s["f1"]
            torch.save({
                "model": model.state_dict(),
                "epoch": ep,
                "f1": best_f1,
                "base": base,
                "in_ch": in_ch,
                "train_events": train_ev,
                "val_events": val_ev,
                "runinfo": run,
            }, best_path)
            best_epoch = ep
            print(f"  -> saved best (F1 {best_f1:.3f})")

        # Resumable state, every epoch (a Colab disconnect loses at most one epoch)
        torch.save({
            "model": model.state_dict(), "optimizer": opt.state_dict(),
            "scheduler": sched.state_dict(), "epoch": ep, "best_f1": best_f1,
            "best_epoch": best_epoch, "history": history,
            "rng": rng_state(loader_gen), "base": base, "in_ch": in_ch,
            "train_events": train_ev, "val_events": val_ev, "runinfo": run,
        }, ckpt_dir / "last.pt")

    with open(ckpt_dir / "history.json", "w") as f:
        json.dump(history, f, indent=2)
    # history.json keeps its list format; the run record goes next to it (A5, C4).
    with open(ckpt_dir / "train_record.json", "w") as f:
        json.dump({"best_val_f1": best_f1, "best_epoch": best_epoch,
                   "train_events": train_ev, "val_events": val_ev,
                   "runinfo": run}, f, indent=2)
    print(f"Best val F1: {best_f1:.3f} -> {best_path}")
    return best_path


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="main.py train",
                                 description="Train the Siamese U-Net on the Landsat events.")
    ap.add_argument("--epochs", type=int, default=50)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--patch", type=int, default=128)
    ap.add_argument("--stride", type=int, default=64)
    ap.add_argument("--base", type=int, default=64)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--output-dir", default=str(CKPT_DIR))
    ap.add_argument("--resume", default=None, help="Resume from a last.pt")
    return ap


def main(argv: list[str] | None = None) -> Path:
    a = build_parser().parse_args(argv)
    return train(epochs=a.epochs, batch_size=a.batch_size, lr=a.lr, patch=a.patch,
                 stride=a.stride, base=a.base, num_workers=a.workers, seed=a.seed,
                 ckpt_dir=a.output_dir, resume=a.resume, args=vars(a))
