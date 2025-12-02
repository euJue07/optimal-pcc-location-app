from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Project-level paths and constants used across modules.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIRS = [
    PROJECT_ROOT / "data" / "processed",
    PROJECT_ROOT / "data" / "raw",
]
LEAFMAP_TILES = "CartoDB Positron"
MAPBOX_STYLE = "mapbox://styles/mapbox/light-v11"
MAPBOX_ENV_KEYS = ("MAPBOX_API_KEY", "MAPBOX_ACCESS_TOKEN")


def load_environment() -> None:
    """Load environment variables from the project-local .env file if present."""
    load_dotenv(PROJECT_ROOT / ".env", override=True)


def get_mapbox_token() -> Optional[str]:
    """Return the first available Mapbox token from environment variables."""
    for key in MAPBOX_ENV_KEYS:
        token = os.environ.get(key)
        if token:
            return token
    return None
