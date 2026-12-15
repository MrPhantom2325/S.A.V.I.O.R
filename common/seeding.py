"""Seeding and RNG-state helpers for reproducible, resumable training (audit C1, C2).

    seed_everything(args.seed)
    g = make_generator(args.seed)
    DataLoader(..., worker_init_fn=worker_init_fn, generator=g)
    ckpt["rng"] = rng_state(g); ... set_rng_state(ckpt["rng"], g)
"""

from __future__ import annotations

import os
import random

import numpy as np
import torch


def seed_everything(seed: int) -> None:
    """Seed Python, NumPy and torch (CPU and CUDA); make cuDNN deterministic."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def worker_init_fn(worker_id: int) -> None:
    """Give each DataLoader worker its own NumPy and Python seed.

    torch already seeds each worker with base_seed + worker_id, where base_seed
    comes from the loader's generator; NumPy and ``random`` are derived from it.
    """
    s = torch.initial_seed() % 2**32
    np.random.seed(s)
    random.seed(s)


def make_generator(seed: int) -> torch.Generator:
    g = torch.Generator()
    g.manual_seed(seed)
    return g


def rng_state(generator: torch.Generator | None = None) -> dict:
    st = {
        "python": random.getstate(),
        "numpy": np.random.get_state(),
        "torch": torch.get_rng_state(),
        "cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
    }
    if generator is not None:
        st["loader"] = generator.get_state()
    return st


def set_rng_state(st: dict, generator: torch.Generator | None = None) -> None:
    # torch.load(map_location="cuda") moves the saved RNG ByteTensors to the GPU;
    # the setters need them on the CPU
    cpu = lambda t: t.cpu() if isinstance(t, torch.Tensor) else t
    random.setstate(st["python"])
    np.random.set_state(st["numpy"])
    torch.set_rng_state(cpu(st["torch"]))
    if st.get("cuda") is not None and torch.cuda.is_available():
        torch.cuda.set_rng_state_all([cpu(t) for t in st["cuda"]])
    if generator is not None and st.get("loader") is not None:
        generator.set_state(cpu(st["loader"]))
