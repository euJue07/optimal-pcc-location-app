from __future__ import annotations

from typing import Iterable

import alphashape
try:
    from scipy.spatial import QhullError
except ImportError:  # pragma: no cover - scipy already required by alphashape
    QhullError = Exception
import geopandas as gpd
import pandas as pd
from shapely.geometry import MultiPolygon, Polygon


def to_geodataframe(score_df: pd.DataFrame) -> "gpd.GeoDataFrame":
    """Convert scored DataFrame to a GeoDataFrame for leafmap rendering."""
    import geopandas as gpd
    from shapely.geometry import Point

    geometry = [Point(lon, lat) for lon, lat in zip(score_df["Longitude"], score_df["Latitude"])]
    return gpd.GeoDataFrame(score_df, geometry=geometry, crs="EPSG:4326")


def compute_concave_hulls(
    gdf: "gpd.GeoDataFrame",
    min_score: float,
    alpha: float = 450.0,
    score_col: str = "Score",
) -> "gpd.GeoDataFrame":
    """Compute concave hull polygons for points above a threshold."""

    gdf_filtered = gdf[gdf[score_col] >= min_score]
    if gdf_filtered.empty:
        return gpd.GeoDataFrame(columns=["geometry"], crs=gdf.crs)

    coords = [(geom.x, geom.y) for geom in gdf_filtered.geometry]
    try:
        hull = alphashape.alphashape(coords, alpha)
    except QhullError:
        return gpd.GeoDataFrame(columns=["geometry"], crs=gdf.crs)

    if isinstance(hull, Polygon):
        polygons = [hull]
    elif isinstance(hull, MultiPolygon):
        polygons = list(hull.geoms)
    else:
        return gpd.GeoDataFrame(columns=["geometry"], crs=gdf.crs)

    return gpd.GeoDataFrame(geometry=polygons, crs=gdf.crs)
