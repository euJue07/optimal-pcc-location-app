from __future__ import annotations

from pathlib import Path
from typing import Tuple

import pandas as pd

from .config import DATA_DIRS, PROJECT_ROOT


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


def load_roads() -> "gpd.GeoDataFrame":
    """Load road geometries from ops_road dataset."""
    import geopandas as gpd

    root = PROJECT_ROOT / "data" / "raw" / "accessibility"
    road_path = root / "ops_road.parquet"
    if not road_path.exists():
        raise FileNotFoundError("ops_road.parquet not found under data/raw/accessibility/")

    roads = gpd.read_parquet(road_path)
    # Ensure WGS84 for map rendering
    if roads.crs and roads.crs.to_epsg() != 4326:
        roads = roads.to_crs("EPSG:4326")
    elif roads.crs is None:
        roads.set_crs("EPSG:4326", inplace=True, allow_override=True)
    return roads


def load_transportation() -> "gpd.GeoDataFrame":
    """Load transportation polygons/points from ops_transportation dataset."""
    import geopandas as gpd

    root = PROJECT_ROOT / "data" / "raw" / "accessibility"
    transpo_path = root / "ops_transportation.parquet"
    if not transpo_path.exists():
        raise FileNotFoundError(
            "ops_transportation.parquet not found under data/raw/accessibility/"
        )

    transpo = gpd.read_parquet(transpo_path)
    if transpo.crs and transpo.crs.to_epsg() != 4326:
        transpo = transpo.to_crs("EPSG:4326")
    elif transpo.crs is None:
        transpo.set_crs("EPSG:4326", inplace=True, allow_override=True)
    prio_category_list = [
        "bus_station",
        "taxi",
        "railway_station",
        "ferry_terminal",
        "bus_stop",
    ]
    if "POICategory" in transpo.columns:
        transpo = transpo.loc[transpo["POICategory"].isin(prio_category_list)].copy()
    return transpo


def load_poi_catalog():
    """Load per-brand POI coordinates from data/raw/poi/* CSVs."""
    import glob

    poi_dir = PROJECT_ROOT / "data" / "raw" / "poi"
    files = glob.glob(str(poi_dir / "*.csv"))
    records = []
    for path in files:
        name = Path(path).stem  # e.g., FastFood-Jollibee
        if "-" not in name:
            continue
        category, poi = name.split("-", 1)
        try:
            df = pd.read_csv(path)
        except Exception:
            continue
        if "lon" not in df.columns or "lat" not in df.columns:
            continue
        df["category"] = category
        df["poi"] = poi.replace("_", " ")
        df["label"] = df.get("branch") if "branch" in df.columns else df.get("name")
        records.append(df[["category", "poi", "label", "lon", "lat"]])
    if not records:
        return pd.DataFrame(columns=["category", "poi", "label", "lon", "lat"])
    return pd.concat(records, ignore_index=True)


def load_boundaries():
    """Load Philippine administrative boundaries (ADM1-ADM3) from raw data."""
    import geopandas as gpd

    boundary_path = PROJECT_ROOT / "data" / "raw" / "phil_bound" / "phl_admbnda_adm3_psa_namria_20231106.shp"
    if not boundary_path.exists():
        raise FileNotFoundError(
            "Boundary shapefile not found at data/raw/phil_bound/. "
            "Expected phl_admbnda_adm3_psa_namria_20231106.shp"
        )
    cols = ["ADM3_EN", "ADM3_PCODE", "ADM2_EN", "ADM2_PCODE", "ADM1_EN", "geometry"]
    gdf = gpd.read_file(boundary_path)
    return gdf[cols]
