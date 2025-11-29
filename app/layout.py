from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
import pandas as pd
import streamlit as st


def sidebar_weight_controls(
    category_weights: pd.DataFrame, poi_weights: pd.DataFrame
) -> Tuple[Dict[str, float], Dict[str, float]]:
    """Render sidebar sliders for category and POI weights."""
    st.sidebar.header("Weight controls")
    st.sidebar.caption(
        "Adjust main factors (per category) and subfactors (per POI) to recompute scores."
    )

    category_values = {}
    for _, row in category_weights.iterrows():
        category_values[row["Category"]] = st.sidebar.slider(
            f"{row['Category']} main factor",
            min_value=0.0,
            max_value=max(200.0, float(row["MainFactor"]) * 1.5),
            value=float(row["MainFactor"]),
            step=1.0,
        )

    st.sidebar.subheader("Subfactors by category")
    subfactor_values = {}
    for category, group in poi_weights.groupby("Category"):
        st.sidebar.markdown(f"**{category}**")
        for _, row in group.iterrows():
            key = f"{row['Category']}::{row['POI']}"
            subfactor_values[key] = st.sidebar.slider(
                f"{row['POI']} ({category})",
                min_value=0.0,
                max_value=max(200.0, float(row["SubFactor"]) * 1.5),
                value=float(row["SubFactor"]),
                step=1.0,
            )
    return category_values, subfactor_values


def map_renderer_controls(max_score: float):
    """Render contour configuration controls and map renderer choice."""
    map_choice = st.sidebar.radio(
        "Map renderer",
        options=["Mapbox contours", "Leafmap contours"],
        help="Use Mapbox/pydeck or Leafmap for stacked contour polygons.",
    )

    st.sidebar.subheader("Contour settings")
    contour_min = st.sidebar.slider(
        "Minimum score for contours", 0.0, max_score, value=min(0.2, max_score), step=0.01
    )
    contour_max = st.sidebar.slider(
        "Maximum score for contours",
        contour_min,
        max_score,
        value=max(min(0.6, max_score), contour_min),
        step=0.01,
    )
    contour_step = st.sidebar.slider(
        "Contour step size", 0.005, 0.2, value=0.025, step=0.005
    )
    leafmap_alpha = st.sidebar.slider(
        "Concavity (alpha)", 50.0, 2000.0, value=450.0, step=10.0
    )

    contour_thresholds = np.arange(contour_min, contour_max + contour_step / 2, contour_step)
    return map_choice, {"alpha": leafmap_alpha, "contour_thresholds": contour_thresholds}
