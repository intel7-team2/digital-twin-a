from __future__ import annotations

import tomllib
from pathlib import Path


def load(path: str | Path) -> dict:
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    if "tag" not in cfg or not cfg["tag"]:
        raise ValueError(f"{path}: no [[tag]] entries")
    return cfg
