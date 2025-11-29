from __future__ import annotations

from typing import Dict, Tuple

import pandas as pd


def compute_weights(
    category_weights: pd.DataFrame,
    poi_weights: pd.DataFrame,
    category_overrides: Dict[str, float],
    subfactor_overrides: Dict[str, float],
) -> pd.Series:
    """Combine main/sub weights into a single weight per POI column."""
    categories = category_weights.copy()
    categories["MainFactor"] = categories["Category"].map(category_overrides)
    categories["MainWeight"] = categories["MainFactor"] / categories["MainFactor"].sum()

    poi = poi_weights.copy()
    poi["SubFactor"] = [
        subfactor_overrides.get(f"{row.Category}::{row.POI}", row.SubFactor)
        for row in poi.itertuples(index=False)
    ]
    poi["SubWeight"] = poi["SubFactor"] / poi.groupby("Category")["SubFactor"].transform(
        "sum"
    )

    weights = poi.merge(categories[["Category", "MainWeight"]], on="Category", how="inner")
    weights["Weight"] = weights["MainWeight"] * weights["SubWeight"]
    weights["POIName"] = weights["Category"] + "_" + weights["POI"]
    return weights.set_index("POIName")["Weight"]


def compute_scores(model_data: pd.DataFrame, weights: pd.Series) -> Tuple[pd.DataFrame, set]:
    """Apply weights to POI columns to get an overall score per point."""
    poi_columns = list(weights.index)
    available = [c for c in poi_columns if c in model_data.columns]
    missing = set(poi_columns) - set(available)
    if not available:
        raise ValueError("No POI columns from the weight table were found in model_data.")

    weighted = model_data[available].mul(weights.loc[available], axis=1)
    scores = weighted.sum(axis=1)

    score_df = model_data[["Latitude", "Longitude"]].copy()
    score_df["Score"] = scores
    score_df["row_id"] = model_data.index
    return score_df, missing


def contribution_breakdown(
    model_row: pd.Series, weights: pd.Series, limit: int = 15
) -> pd.DataFrame:
    """Return weighted contributions for a selected row."""
    common = [c for c in weights.index if c in model_row.index]
    contrib = model_row[common] * weights.loc[common]
    contrib = contrib.sort_values(ascending=False)
    return (
        contrib.head(limit)
        .reset_index()
        .rename(columns={"index": "POI", 0: "Weighted Value"})
    )
