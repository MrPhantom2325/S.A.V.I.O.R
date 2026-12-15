"""Shared pytest set-up: make the repo's folders importable."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLUSTERING = ROOT / "Clustering"
FLOOD = ROOT / "flood-management"

for p in (ROOT, CLUSTERING, FLOOD):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
