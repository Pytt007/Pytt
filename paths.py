#!/usr/bin/env python3
"""
Portable Runtime Path Resolver for Pytt (paths.py)
Cleanly separates:
  - BUNDLE_DIR (read-only app assets: viewer/, config.example.json)
  - APP_DATA_DIR (writable per-user data: config.json, data/, notes/, models/, .cache/)

In source/dev mode (python server.py):
  BUNDLE_DIR == APP_DATA_DIR == repository root (100% backward-compatible).
In frozen Windows .exe mode (PyInstaller):
  BUNDLE_DIR   == sys._MEIPASS / exe directory (e.g. C:\\Program Files\\Pytt\\_internal)
  APP_DATA_DIR == %LOCALAPPDATA%\\Pytt (writable without admin privileges; override via PYTT_DATA_DIR).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

IS_FROZEN: bool = bool(getattr(sys, "frozen", False))

if IS_FROZEN:
    EXE_DIR: Path = Path(sys.executable).resolve().parent
    BUNDLE_DIR: Path = Path(getattr(sys, "_MEIPASS", EXE_DIR)).resolve()
    _default_data = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Pytt"
    APP_DATA_DIR: Path = Path(os.environ.get("PYTT_DATA_DIR") or _default_data).resolve()
else:
    EXE_DIR = Path(__file__).resolve().parent
    BUNDLE_DIR = EXE_DIR
    APP_DATA_DIR = Path(os.environ["PYTT_DATA_DIR"]).resolve() if os.environ.get("PYTT_DATA_DIR") else EXE_DIR

VIEWER_DIR: Path = (BUNDLE_DIR / "viewer").resolve()
CONFIG_EXAMPLE_PATH: Path = BUNDLE_DIR / "config.example.json"

CONFIG_PATH: Path = APP_DATA_DIR / "config.json"
DATA_DIR: Path = APP_DATA_DIR / "data"
NOTES_DIR_DEFAULT: Path = APP_DATA_DIR / "notes"
CACHE_DIR: Path = APP_DATA_DIR / ".cache"
TTS_CACHE_DIR: Path = CACHE_DIR / "tts"
MODELS_DIR: Path = APP_DATA_DIR / "models"
WORKSPACE_DIR: Path = APP_DATA_DIR / "workspace"

# In frozen mode, graph-data.js lives in writable user cache instead of read-only Program Files
GRAPH_DATA_PATH: Path = (CACHE_DIR / "graph-data.js") if IS_FROZEN else (VIEWER_DIR / "graph-data.js")


def ensure_user_dirs() -> None:
    """Create writable per-user directories safely on first launch."""
    for d in (DATA_DIR, NOTES_DIR_DEFAULT, CACHE_DIR, TTS_CACHE_DIR, MODELS_DIR, WORKSPACE_DIR):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
