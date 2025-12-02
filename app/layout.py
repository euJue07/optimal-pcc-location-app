from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
import pandas as pd
import streamlit as st


def sidebar_weight_controls(
    category_weights: pd.DataFrame, poi_weights: pd.DataFrame
) -> Tuple[Dict[str, float], Dict[str, float]]:
    """Render sidebar sliders for category and POI weights inside popovers."""
    st.sidebar.header("Weight controls")
    st.sidebar.caption("Adjust sliders inside each popover to recompute scores.")

    category_values: Dict[str, float] = {}
    with st.sidebar.popover("Category weights", use_container_width=True):
        st.caption("Main factors per category")
        for _, row in category_weights.iterrows():
            category_values[row["Category"]] = st.slider(
                f"{row['Category']}",
                min_value=0.0,
                max_value=max(200.0, float(row["MainFactor"]) * 1.5),
                value=float(row["MainFactor"]),
                step=1.0,
            )

    st.sidebar.subheader("Subfactors")
    subfactor_values: Dict[str, float] = {}
    for category, group in poi_weights.groupby("Category"):
        with st.sidebar.popover(f"{category} subfactors", use_container_width=True):
            st.caption(f"Adjust POIs under {category}")
            for _, row in group.iterrows():
                key = f"{row['Category']}::{row['POI']}"
                subfactor_values[key] = st.slider(
                    f"{row['POI']}",
                    min_value=0.0,
                    max_value=max(200.0, float(row["SubFactor"]) * 1.5),
                    value=float(row["SubFactor"]),
                    step=1.0,
                )
    return category_values, subfactor_values


def map_renderer_controls(max_score: float):
    """Render contour configuration controls."""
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
    opacity = st.sidebar.slider(
        "Polygon opacity", 0.05, 0.8, value=0.28, step=0.01, help="Adjust fill opacity for all polygons"
    )

    contour_thresholds = np.arange(contour_min, contour_max + contour_step / 2, contour_step)
    return {"alpha": leafmap_alpha, "contour_thresholds": contour_thresholds, "opacity": opacity}
