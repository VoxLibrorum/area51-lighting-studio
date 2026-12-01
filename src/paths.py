"""Per-user storage for the standalone release, separate from earlier prototypes."""
import os
from pathlib import Path


def xdg_directory(variable, fallback):
    value = os.environ.get(variable)
    # XDG base directories must be absolute. Ignore invalid relative overrides.
    return Path(value) if value and Path(value).is_absolute() else Path.home() / fallback


STATE_DIR = xdg_directory('XDG_STATE_HOME', '.local/state') / 'area51-lighting-studio'
DATA_DIR = xdg_directory('XDG_DATA_HOME', '.local/share') / 'area51-lighting-studio'
THEME_DIR = DATA_DIR / 'themes'
MAP_DIR = DATA_DIR / 'case-map'
