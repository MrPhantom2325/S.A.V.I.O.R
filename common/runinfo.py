"""Run record saved into every checkpoint and results JSON (audit C4).

    from common.runinfo import runinfo
    ckpt["runinfo"] = runinfo(args)

The trainers live in sub-folders; they put the repository root on sys.path
before importing this module.
"""

from __future__ import annotations

import datetime as _dt
import platform
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _git(*cmd: str) -> str | None:
    try:
        out = subprocess.run(["git", *cmd], cwd=REPO_ROOT, capture_output=True,
                             text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _jsonable(v):
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    return str(v)


def runinfo(args=None) -> dict:
    """Arguments, code version and software/hardware versions of this run.

    ``args`` is an argparse.Namespace, a dict, or None.
    """
    if args is None:
        a = {}
    elif isinstance(args, dict):
        a = dict(args)
    else:
        a = vars(args)

    status = _git("status", "--porcelain", "--untracked-files=no")
    info = {
        "args": _jsonable(a),
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": None if status is None else bool(status),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "torch": None,
        "cuda": None,
        "cudnn": None,
        "gpu": None,
        "utc": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        import torch

        info["torch"] = torch.__version__
        info["cuda"] = torch.version.cuda
        info["cudnn"] = torch.backends.cudnn.version() if torch.backends.cudnn.is_available() else None
        if torch.cuda.is_available():
            info["gpu"] = torch.cuda.get_device_name(0)
    except ImportError:
        pass
    return info
