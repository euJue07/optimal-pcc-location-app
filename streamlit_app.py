"""
Interactive PCC location explorer.

Adjust category and subfactor weights from the notebook to recompute scores
and visualize a heatmap of candidate points.
"""

from __future__ import annotations

import pydeck as pdk
import streamlit as st
from shapely.geometry import Point, Polygon

from app.config import get_mapbox_token, load_environment
from app.data_loader import load_boundaries, load_inputs
from app.hulls import to_geodataframe
from app.layout import map_renderer_controls, sidebar_weight_controls
from app.maps import (
    build_leafmap_map,
    build_mapbox_contours,
    prepare_mapbox_polygons,
)
from app.scoring import compute_scores, compute_weights, contribution_breakdown


def render_app() -> None:
    load_environment()
    mapbox_token = get_mapbox_token()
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
            model_data, category_weights, poi_weights, model_filename = load_inputs()
        except FileNotFoundError:
            st.error("Data files not found under data/processed/ or data/raw/.")
            st.stop()
        except Exception as exc:  # pragma: no cover - surfaced in UI
            st.exception(exc)
            st.stop()

    # Load administrative boundaries for filtering (optional)
    boundaries = None
    boundary_warning = None
    try:
        boundaries = load_boundaries()
    except FileNotFoundError:
        boundary_warning = "Boundary shapefile not found under data/raw/phil_bound/. Showing all locations."
    except Exception as exc:  # pragma: no cover - surfaced in UI
        boundary_warning = f"Could not load boundaries: {exc}"

    # Location filters
    selected_region = "All"
    selected_province = "All"
    selected_city = "All"
    if boundaries is not None:
        st.sidebar.header("Location filter")
        regions = ["All"] + sorted(boundaries["ADM1_EN"].dropna().unique())
        selected_region = st.sidebar.selectbox("Region", regions, index=0)
        region_df = boundaries if selected_region == "All" else boundaries[
            boundaries["ADM1_EN"] == selected_region
        ]

        provinces = ["All"] + sorted(region_df["ADM2_EN"].dropna().unique())
        selected_province = st.sidebar.selectbox("Province", provinces, index=0)
        province_df = region_df if selected_province == "All" else region_df[
            region_df["ADM2_EN"] == selected_province
        ]

        cities = ["All"] + sorted(province_df["ADM3_EN"].dropna().unique())
        selected_city = st.sidebar.selectbox("City/Municipality", cities, index=0)
        city_df = province_df if selected_city == "All" else province_df[
            province_df["ADM3_EN"] == selected_city
        ]
    else:
        city_df = None

    working_data = model_data
    active_filter_label = "All locations"
    if city_df is not None and not city_df.empty:
        try:
            import geopandas as gpd

            target_geom = city_df.geometry.union_all()
            points = gpd.GeoDataFrame(
                model_data,
                geometry=gpd.points_from_xy(model_data["Longitude"], model_data["Latitude"]),
                crs="EPSG:4326",
            )
            if city_df.crs and points.crs != city_df.crs:
                points = points.to_crs(city_df.crs)
            mask = points.geometry.apply(target_geom.covers)
            working_data = model_data[mask]
            parts = []
            for value in (selected_region, selected_province, selected_city):
                if value != "All":
                    parts.append(value)
            active_filter_label = " / ".join(parts) if parts else "All locations"
        except Exception as exc:  # pragma: no cover - surfaced in UI
            st.warning(f"Failed to apply boundary filter: {exc}")
    elif city_df is not None and city_df.empty:
        st.warning("No boundaries found for the selected filters. Showing all locations.")

    if boundary_warning:
        st.info(boundary_warning)

    if working_data.empty:
            st.warning("No scored points available for the selected filter.")
            st.stop()

    poi_lookup = (
        poi_weights.assign(POIName=poi_weights["Category"] + "_" + poi_weights["POI"])
        .set_index("POIName")["Category"]
    )

    category_values, subfactor_values = sidebar_weight_controls(category_weights, poi_weights)
    weights = compute_weights(category_weights, poi_weights, category_values, subfactor_values)

    score_df, missing_columns = compute_scores(working_data, weights)
    max_score = float(score_df["Score"].max())
    if missing_columns:
        st.warning(
            f"Columns missing from model data (ignored in scoring): {sorted(missing_columns)}"
        )

    map_settings = map_renderer_controls(max_score)
    st.caption(f"Active area: {active_filter_label}")
    popover_area = st.container()

    map_height = 900
    # Always use Mapbox contours as default renderer
    poly_key = (
        model_filename,
        active_filter_label,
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
        if (
            "active_poly_idx" not in st.session_state
            or st.session_state.active_poly_idx >= len(selected_polygons)
        ):
            st.session_state.active_poly_idx = 0

        try:
            gdf = to_geodataframe(score_df)
            error_msg = None
        except Exception:
            gdf = None
            error_msg = "Unable to compute details for this polygon."

        col_prev, col_map, col_next = st.columns([1, 8, 1], gap="medium")
        with col_prev:
            if st.button("", icon=":material/arrow_back_ios:", width="stretch"):
                st.session_state.active_poly_idx = (
                    st.session_state.active_poly_idx - 1
                ) % len(selected_polygons)
        with col_next:
            if st.button("", icon=":material/arrow_forward_ios:", width="stretch"):
                st.session_state.active_poly_idx = (
                    st.session_state.active_poly_idx + 1
                ) % len(selected_polygons)

        active_idx = st.session_state.active_poly_idx
        active_poly = selected_polygons[active_idx]
        center = active_poly.get("centroid")

        inside = None
        if gdf is not None and not error_msg:
            try:
                active_shape = Polygon(active_poly["coordinates"])
                # Use covers to include boundary points that define the hull
                inside = gdf[gdf.geometry.apply(active_shape.covers)]
            except Exception:
                error_msg = "Unable to compute details for this polygon."

        deck = build_mapbox_contours(
            all_polygons=all_polygons,
            selected_polygons=selected_polygons,
            active_index=active_idx,
            view_center=center,
            mapbox_token=mapbox_token,
            opacity=map_settings["opacity"],
        )
        with col_map:
            st.markdown(
                f"**Polygon {active_idx + 1} / {len(selected_polygons)}**",
                help="Use Previous/Next to cycle through selected polygons.",
            )
            st.caption(
                f"Threshold ≥ {active_poly['threshold']:.3f} | "
                f"Max score inside: {active_poly['max_score']:.3f}"
            )
            st.pydeck_chart(deck, width="stretch", height=map_height)
            if not mapbox_token:
                st.info(
                    "Mapbox token not found. Using OpenStreetMap tiles as a fallback. "
                    "Set MAPBOX_API_KEY (or MAPBOX_ACCESS_TOKEN) to restore Mapbox basemap."
                )

        if error_msg:
            st.warning(error_msg)
        elif inside is not None:
            if inside.empty:
                st.info("No scored points inside this polygon.")
            else:
                top_points = (
                    inside[["Latitude", "Longitude", "Score", "row_id"]]
                    .nlargest(5, "Score")
                    .rename(columns={"row_id": "Row ID"})
                )

                top_row_id = top_points.iloc[0]["Row ID"]
                if top_row_id in working_data.index:
                    breakdown = contribution_breakdown(
                        working_data.loc[top_row_id], weights, limit=10
                    )
                    breakdown["Category"] = breakdown["POI"].map(poi_lookup)
                    total_val = breakdown["Weighted Value"].sum() or 1.0
                    cat_totals = (
                        breakdown.groupby("Category", dropna=True)["Weighted Value"]
                        .sum()
                        .reset_index()
                        .sort_values("Weighted Value", ascending=False)
                    )
                    cat_totals = cat_totals[cat_totals["Weighted Value"] > 0]
                    if not cat_totals.empty:
                        cat_totals["percent"] = (cat_totals["Weighted Value"] / total_val) * 100
                        cat_totals["cumulative"] = cat_totals["percent"].cumsum()
                        top_slice = cat_totals[cat_totals["cumulative"] <= 80]
                        if top_slice.empty:
                            top_slice = cat_totals.head(1)
                        with popover_area:
                            st.markdown("**Top drivers**")
                            for cat_row in top_slice.itertuples(index=False):
                                with st.popover(
                                    f"{cat_row.Category} ({cat_row.percent:.1f}%)",
                                    use_container_width=True,
                                ):
                                    st.caption("Leading POIs in this category")
                                    top_pois = (
                                        breakdown[breakdown["Category"] == cat_row.Category]
                                        .head(10)
                                    )
                                    for poi_row in top_pois.itertuples(index=False):
                                        btn_key = f"poi-{active_idx}-{poi_row.POI}"
                                        st.button(poi_row.POI, key=btn_key)
                    # Clear the info column content when details are shown above
                    st.empty()

    st.caption(f"Data source: {model_filename}")


if __name__ == "__main__":
    render_app()
