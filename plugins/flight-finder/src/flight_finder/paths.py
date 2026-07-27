"""Where the plugin keeps things.

Everything is contained in the plugin directory. `data/` is git-tracked plain
text; `var/` is gitignored and fully rebuildable from it.
"""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PLUGIN_ROOT = PACKAGE_ROOT.parent.parent


def data_dir() -> Path:
    """Tracked: schema and curated airport knowledge."""
    return Path(os.environ.get("FLIGHT_FINDER_DATA_DIR", PLUGIN_ROOT / "data"))


def var_dir() -> Path:
    """Derived: the database and transient caches. Safe to delete entirely."""
    path = Path(os.environ.get("FLIGHT_FINDER_VAR_DIR", PLUGIN_ROOT / "var"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return var_dir() / "flight-finder.db"


def schema_path() -> Path:
    """The schema ships with the package, so it ignores the data-dir override.

    FLIGHT_FINDER_DATA_DIR relocates *curated content*; the schema is code.
    """
    return PLUGIN_ROOT / "data" / "schema.sql"


def airports_dir() -> Path:
    path = data_dir() / "airports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def retention_days() -> int:
    """0 means delete fare data as soon as the search is ranked."""
    return int(os.environ.get("FLIGHT_FINDER_RETENTION_DAYS", "7"))


def retention_runs() -> int:
    """Hard cap so a burst of searches in one day cannot balloon the file."""
    return int(os.environ.get("FLIGHT_FINDER_RETENTION_RUNS", "50"))
