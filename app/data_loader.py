from __future__ import annotations

from pathlib import Path
from typing import Tuple

import pandas as pd

from .config import DATA_DIRS


def find_data_dir() -> Path:
    """Return the first directory that contains the required data files."""
    for path in DATA_DIRS:
        category_weight = path / "category_weight.csv"
        poi_weight = path / "poi_weight.csv"
        if category_weight.exists() and poi_weight.exists():
            return path
    raise FileNotFoundError("No data directory found under data/processed/ or data/raw/.")


def load_inputs() -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, str]:
    """Load model data plus weight tables from disk."""
    data_dir = find_data_dir()
    category_weights = pd.read_csv(data_dir / "category_weight.csv")
    poi_weights = pd.read_csv(data_dir / "poi_weight.csv")

    category_weights["MainFactor"] = pd.to_numeric(
        category_weights["MainFactor"], errors="coerce"
    ).fillna(0)
    poi_weights["SubFactor"] = pd.to_numeric(
        poi_weights["SubFactor"], errors="coerce"
    ).fillna(0)

    model_path = data_dir / "model_data_transformed.parquet"
    if not model_path.exists():
        model_path = data_dir / "model_data.parquet"
    model_data = pd.read_parquet(model_path)

    return model_data, category_weights, poi_weights, model_path.name
