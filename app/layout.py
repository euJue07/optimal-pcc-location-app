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
                step=5.0,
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
                    step=5.0,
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
    top_driver_cutoff = st.sidebar.slider(
        "Top driver coverage (%)", 50, 100, value=90, step=5, help="Cumulative category share for popovers"
    )
    top_driver_limit = st.sidebar.slider(
        "Max categories to show", 1, 10, value=3, step=1, help="Cap on categories rendered in popovers"
    )
    poi_radius_m = st.sidebar.slider(
        "Nearby POI radius (m)", 100, 2000, value=500, step=50, help="Limit displayed POIs to this radius from active point"
    )

    contour_thresholds = np.arange(contour_min, contour_max + contour_step / 2, contour_step)
    return {
        "alpha": leafmap_alpha,
        "contour_thresholds": contour_thresholds,
        "opacity": opacity,
        "top_driver_cutoff": top_driver_cutoff,
        "top_driver_limit": top_driver_limit,
        "poi_radius_m": poi_radius_m,
    }
