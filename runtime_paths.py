"""Filesystem locations for shipped assets and writable runtime state.

A source checkout keeps the historical layout: state JSON files and ``.cache``
live beside the modules unless an override is set. An installed wheel writes
to the per-user application-data directory so ``site-packages`` remains
read-only and package upgrades do not discard user settings.

Environment overrides:
  SPACEBUDS_DATA_DIR   writable state directory (settings, themes, profiles,
                       hooks, custom EQ, colour variants)
  SPACEBUDS_CACHE_DIR  cache directory (OTA firmware and PAG downloads)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "oraimo-sound"

PACKAGE_DIR = Path(__file__).resolve().parent
UI_ROOT = PACKAGE_DIR / "ui"
_SOURCE_MARKER = PACKAGE_DIR / "pyproject.toml"


def is_source_checkout() -> bool:
    return _SOURCE_MARKER.is_file()


def _default_user_data_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_DIR_NAME
        return Path.home() / "AppData" / "Roaming" / APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    base = os.environ.get("XDG_CONFIG_HOME", "").strip()
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / APP_DIR_NAME


def resolve_data_dir(env: dict[str, str] | None = None) -> Path:
    environ = os.environ if env is None else env
    override = str(environ.get("SPACEBUDS_DATA_DIR", "")).strip()
    if override:
        return Path(override).expanduser()
    if is_source_checkout():
        return PACKAGE_DIR
    return _default_user_data_dir()


def resolve_cache_dir(data_dir: Path, env: dict[str, str] | None = None) -> Path:
    environ = os.environ if env is None else env
    override = str(environ.get("SPACEBUDS_CACHE_DIR", "")).strip()
    if override:
        return Path(override).expanduser()
    if data_dir == PACKAGE_DIR:
        return PACKAGE_DIR / ".cache"
    return data_dir / "cache"


DATA_DIR = resolve_data_dir()
CACHE_DIR = resolve_cache_dir(DATA_DIR)
