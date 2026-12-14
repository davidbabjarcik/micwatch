"""Kam sa ukladajú presety, nastavenia a logy."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir(demo: bool = False) -> Path:
    override = os.environ.get("MICWATCH_DATA")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home())) / "MicWatch"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "MicWatch"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "micwatch"
    # demo má vlastný priečinok, aby nemiešalo umelé udalosti so skutočnými
    return base / "demo" if demo else base


def ui_dir() -> Path:
    return Path(__file__).resolve().parent / "ui"
