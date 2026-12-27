"""Where Indexa keeps its (non-secret) settings on this computer."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def config_dir() -> Path:
    """Per-user settings folder. ``INDEXA_HOME`` overrides it (used by tests)."""
    override = os.environ.get("INDEXA_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "indexa"


def data_dir() -> Path:
    """Per-user folder for results Indexa keeps, such as AI visibility runs.

    ``INDEXA_HOME`` overrides it (used by tests)."""
    override = os.environ.get("INDEXA_HOME")
    if override:
        return Path(override) / "data"
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "indexa"
