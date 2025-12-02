"""
Interactive PCC location explorer.

Adjust category and subfactor weights from the notebook to recompute scores
and visualize a heatmap of candidate points.
"""

from __future__ import annotations

import pydeck as pdk
import streamlit as st

from app.config import get_mapbox_token, load_environment
from app.data_loader import find_data_dir, load_inputs
from app.layout import map_renderer_controls, sidebar_weight_controls
from app.maps import (
    build_leafmap_map,
    build_mapbox_contours,
    prepare_mapbox_polygons,
)
from app.scoring import compute_scores, compute_weights


@st.cache_data(show_spinner=False)
def cached_load_inputs(
    category_mtime: float, poi_mtime: float, model_mtime: float, model_name: str
):
    """Load model data and weights, cached on source file metadata."""

    return load_inputs()


def render_app() -> None:
    load_environment()
    mapbox_token = get_mapbox_token()
    if mapbox_token:
        pdk.settings.mapbox_key = mapbox_token
    st.set_page_config(
        page_title="PCC Location Heatmap",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(
        """
        <style>
        .block-container { padding: 1rem 1rem 0 1rem; }
        button[title="View fullscreen"] { display: none; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.title("PCC optimal location heatmap")

    with st.spinner("Loading data..."):
        try:
            data_dir = find_data_dir()
            category_path = data_dir / "category_weight.csv"
            poi_path = data_dir / "poi_weight.csv"

            model_path = data_dir / "model_data_transformed.parquet"
            if not model_path.exists():
                model_path = data_dir / "model_data.parquet"

            (
                model_data,
                category_weights,
                poi_weights,
                model_filename,
            ) = cached_load_inputs(
                category_path.stat().st_mtime,
                poi_path.stat().st_mtime,
                model_path.stat().st_mtime,
                model_path.name,
            )
        except FileNotFoundError:
            st.error("Data files not found under data/processed/ or data/raw/.")
            st.stop()
        except Exception as exc:  # pragma: no cover - surfaced in UI
            st.exception(exc)
            st.stop()

    category_values, subfactor_values = sidebar_weight_controls(
        category_weights, poi_weights
    )
    weights = compute_weights(
        category_weights, poi_weights, category_values, subfactor_values
    )

    score_df, missing_columns = compute_scores(model_data, weights)
    max_score = float(score_df["Score"].max())
    if missing_columns:
        st.warning(
            f"Columns missing from model data (ignored in scoring): {sorted(missing_columns)}"
        )

    map_choice, map_settings = map_renderer_controls(max_score)

    map_height = 900
    if map_choice == "Leafmap contours":
        try:
            leafmap_obj = build_leafmap_map(
                score_df,
                map_settings["contour_thresholds"],
                alpha=map_settings["alpha"],
            )
            leafmap_obj.to_streamlit(height=map_height)
        except ImportError:
            st.error(
                "Leafmap dependencies not installed. Install leafmap, geopandas, "
                "shapely, alphashape."
            )
        except Exception as exc:  # pragma: no cover - surfaced in UI
            st.exception(exc)
    else:
        poly_key = (
            model_filename,
            tuple(map_settings["contour_thresholds"]),
            float(map_settings["alpha"]),
        )
        polygon_cache = st.session_state.setdefault("polygon_cache", {})

        # Reset active index when inputs change
        if st.session_state.get("last_poly_key") != poly_key:
            st.session_state.active_poly_idx = 0

        if poly_key in polygon_cache:
            all_polygons, selected_polygons = polygon_cache[poly_key]
        else:
            with st.spinner("Computing polygons..."):
                progress = st.progress(0, text="Preparing contours...")

                def _update_progress(i: int, total: int) -> None:
                    total = max(total, 1)
                    percent = int(min(100, (i / total) * 100))
                    progress.progress(percent, text=f"Contours {i}/{total}")

                all_polygons, selected_polygons = prepare_mapbox_polygons(
                    score_df,
                    map_settings["contour_thresholds"],
                    alpha=map_settings["alpha"],
                    k=10,
                    progress_callback=_update_progress,
                )
                progress.empty()
                polygon_cache[poly_key] = (all_polygons, selected_polygons)
        st.session_state.last_poly_key = poly_key
        if not selected_polygons or not all_polygons:
            st.warning("No polygons available at the selected thresholds.")
        else:
            if "active_poly_idx" not in st.session_state or st.session_state.active_poly_idx >= len(
                selected_polygons
            ):
                st.session_state.active_poly_idx = 0

            col_prev, col_next = st.columns([1, 1], gap="small")
            with col_prev:
                if st.button("Previous polygon", use_container_width=True):
                    st.session_state.active_poly_idx = (
                        st.session_state.active_poly_idx - 1
                    ) % len(selected_polygons)
            with col_next:
                if st.button("Next polygon", use_container_width=True):
                    st.session_state.active_poly_idx = (
                        st.session_state.active_poly_idx + 1
                    ) % len(selected_polygons)

            active_idx = st.session_state.active_poly_idx
            center = selected_polygons[active_idx].get("centroid")
            st.markdown(
                f"**Polygon {active_idx + 1} / {len(selected_polygons)}**",
                help="Use Previous/Next to cycle through selected polygons.",
            )

            deck = build_mapbox_contours(
                all_polygons=all_polygons,
                selected_polygons=selected_polygons,
                active_index=active_idx,
                view_center=center,
                mapbox_token=mapbox_token,
            )
            st.pydeck_chart(deck, width="stretch", height=map_height)
            if not mapbox_token:
                st.info(
                    "Mapbox token not found. Using OpenStreetMap tiles as a fallback. "
                    "Set MAPBOX_API_KEY (or MAPBOX_ACCESS_TOKEN) to restore Mapbox basemap."
                )

    st.caption(f"Data source: {model_filename}")


if __name__ == "__main__":
    render_app()
