"""
Interactive PCC location explorer.

Adjust category and subfactor weights from the notebook to recompute scores
and visualize a heatmap of candidate points.
"""

from __future__ import annotations

import streamlit as st
from shapely.geometry import Polygon

from app.config import get_mapbox_token, load_environment
from app.data_loader import load_boundaries, load_inputs, load_poi_catalog, load_roads
from app.hulls import to_geodataframe
from app.layout import map_renderer_controls, sidebar_weight_controls
from app.maps import (
    build_mapbox_contours,
    haversine_km,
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
        boundary_warning = (
            "Boundary shapefile not found under data/raw/phil_bound/. Showing all locations."
        )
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
        region_df = (
            boundaries
            if selected_region == "All"
            else boundaries[boundaries["ADM1_EN"] == selected_region]
        )

        provinces = ["All"] + sorted(region_df["ADM2_EN"].dropna().unique())
        selected_province = st.sidebar.selectbox("Province", provinces, index=0)
        province_df = (
            region_df
            if selected_province == "All"
            else region_df[region_df["ADM2_EN"] == selected_province]
        )

        cities = ["All"] + sorted(province_df["ADM3_EN"].dropna().unique())
        selected_city = st.sidebar.selectbox("City/Municipality", cities, index=0)
        city_df = (
            province_df
            if selected_city == "All"
            else province_df[province_df["ADM3_EN"] == selected_city]
        )
    else:
        city_df = None

    working_data = model_data
    active_filter_label = "All locations"
    filter_key = "All"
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
            filter_key = active_filter_label
        except Exception as exc:  # pragma: no cover - surfaced in UI
            st.warning(f"Failed to apply boundary filter: {exc}")
    elif city_df is not None and city_df.empty:
        st.warning("No boundaries found for the selected filters. Showing all locations.")

    if boundary_warning:
        st.info(boundary_warning)

    if working_data.empty:
        st.warning("No scored points available for the selected filter.")
        st.stop()

    try:
        roads = load_roads()
    except FileNotFoundError:
        roads = None
    except Exception as exc:  # pragma: no cover - surfaced in UI
        roads = None
        st.info(f"Road overlay unavailable: {exc}")

    poi_catalog = load_poi_catalog()
    poi_lookup = poi_weights.assign(
        POIName=poi_weights["Category"] + "_" + poi_weights["POI"]
    ).set_index("POIName")["Category"]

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
        st.session_state.pop("poi_selection", None)
        st.session_state.pop("active_poi_choice", None)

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

        try:
            gdf = to_geodataframe(score_df)
            error_msg = None
        except Exception:
            gdf = None
            error_msg = "Unable to compute details for this polygon."

        col_map = st.container()
        active_idx = st.session_state.active_poly_idx
        active_poly = selected_polygons[active_idx]
        center = active_poly.get("centroid")

        # Clear POI selection if polygon changes
        if st.session_state.get("last_poly_idx") != active_idx:
            st.session_state.pop("active_poi_choice", None)
            st.session_state.pop("poi_selection", None)
        st.session_state.last_poly_idx = active_idx

        nearby_poi_layer = []
        road_layer = []
        show_roads_flag = st.session_state.get("show_roads", False)
        road_cats_flag = st.session_state.get("road_cats", [])
        inside = None
        if gdf is not None and not error_msg:
            try:
                active_shape = Polygon(active_poly["coordinates"])
                # Use covers to include boundary points that define the hull
                inside = gdf[gdf.geometry.apply(active_shape.covers)]
            except Exception:
                error_msg = "Unable to compute details for this polygon."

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
                breakdown = contribution_breakdown(working_data.loc[top_row_id], weights, limit=10)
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
                    cutoff = map_settings.get("top_driver_cutoff", 90)
                    top_slice = cat_totals[cat_totals["cumulative"] <= cutoff]
                    if top_slice.empty:
                        top_slice = cat_totals.head(1)
                    limit = map_settings.get("top_driver_limit", 3)
                    top_slice = top_slice.head(limit)
                    options = []
                    for cat_row in top_slice.itertuples(index=False):
                        if cat_row.Category.lower() == "population":
                            continue
                        top_pois = breakdown[breakdown["Category"] == cat_row.Category].head(5)
                        for poi_name in top_pois["POI"]:
                            base_poi = poi_name.split("_", 1)[-1]
                            options.append(f"{cat_row.Category}::{base_poi}")

                    default_opts = options.copy()
                    # Reset persisted selection when filter changes
                    if st.session_state.get("last_filter_key") != filter_key:
                        st.session_state.pop("poi_selection", None)
                        st.session_state.pop("active_poi_choice", None)
                    st.session_state.last_filter_key = filter_key

                    selected_opts = st.session_state.get("poi_selection", default_opts)
                    selected_opts = [opt for opt in selected_opts if opt in options]
                    if "poi_selection" not in st.session_state:
                        st.session_state.poi_selection = selected_opts or default_opts
                    selected_pairs = []
                    for opt in selected_opts or default_opts:
                        if "::" in opt:
                            cat_val, poi_val = opt.split("::", 1)
                            selected_pairs.append({"category": cat_val, "poi": poi_val})
                    st.session_state.active_poi_choice = {
                        "pairs": selected_pairs,
                        "active_point": (center[0], center[1]) if center else None,
                    }

                # Build nearby POI layer if a choice is active
                choice = st.session_state.get("active_poi_choice")
                if choice and center and not poi_catalog.empty:

                    def _norm(val: str) -> str:
                        return str(val).lower().replace("_", "").replace(" ", "").strip()

                    pairs = choice.get("pairs", [])
                    if pairs:
                        cat_norms = {_norm(p["category"]) for p in pairs}
                        poi_norms = {_norm(p["poi"]) for p in pairs}

                        cat_match = poi_catalog["category"].apply(_norm).isin(cat_norms)
                        poi_match = poi_catalog["poi"].apply(_norm).isin(poi_norms)
                        subset = poi_catalog[cat_match & poi_match]
                        if not subset.empty:
                            subset = subset.copy()
                            subset["dist_km"] = subset.apply(
                                lambda r: haversine_km(center[0], center[1], r["lon"], r["lat"]),
                                axis=1,
                            )
                            max_km = (map_settings.get("poi_radius_m", 500) or 500) / 1000.0
                            subset = subset[subset["dist_km"] <= max_km]
                            subset = subset.nsmallest(50, "dist_km")
                            palette = [
                                "#ff7043",
                                "#4285F4",
                                "#34A853",
                                "#FBBC05",
                                "#9C27B0",
                                "#00ACC1",
                                "#EF6C00",
                            ]
                            nearby_poi_layer = []
                            for row in subset.itertuples(index=False):
                                cat_norm = _norm(row.category)
                                color = palette[hash(cat_norm) % len(palette)]
                                color_enc = color.lstrip("#")
                                nearby_poi_layer.append(
                                    {
                                        "coordinates": [row.lon, row.lat],
                                        "icon_data": {
                                            "url": f"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='24' height='24' fill='%23{color_enc}'><path d='M12 2c-3.3 0-6 2.6-6 5.8 0 4.4 6 11.2 6 11.2s6-6.8 6-11.2C18 4.6 15.3 2 12 2zm0 8.2c-1.3 0-2.4-1-2.4-2.4 0-1.3 1.1-2.4 2.4-2.4 1.4 0 2.4 1.1 2.4 2.4 0 1.4-1 2.4-2.4 2.4z'/></svg>",
                                            "width": 24,
                                            "height": 24,
                                            "anchorY": 24,
                                            "anchorX": 12,
                                        },
                                        "tooltip": "",
                                        "category": row.category,
                                        "poi": row.poi,
                                        "label": getattr(row, "label", "") or "",
                                        "lat": f"{row.lat:.4f}",
                                        "lon": f"{row.lon:.4f}",
                                        "dist_km": f"{row.dist_km:.1f}",
                                    }
                                )

        if show_roads_flag and roads is not None and center:
            road_cats_use = road_cats_flag or sorted(roads["POICategory"].dropna().unique())
            try:
                subset = roads[roads["POICategory"].isin(road_cats_use)].copy()
                # Quick spatial filter using bbox
                active_shape = Polygon(active_poly["coordinates"])
                minx, miny, maxx, maxy = active_shape.bounds
                subset = subset.cx[minx:maxx, miny:maxy]
                if not subset.empty:
                    color_map = {
                        "primary": [66, 133, 244, 160],
                        "secondary": [244, 180, 0, 140],
                        "tertiary": [52, 168, 83, 140],
                    }
                    for geom, cat, name in zip(
                        subset.geometry, subset["POICategory"], subset["POIName"]
                    ):
                        if geom is None:
                            continue
                        if geom.geom_type == "LineString":
                            coords = list(geom.coords)
                        elif geom.geom_type == "MultiLineString":
                            coords = [pt for line in geom for pt in line.coords]
                        else:
                            continue
                        if not coords:
                            continue
                        road_layer.append(
                            {
                                "path": coords,
                                "color": color_map.get(cat, [160, 160, 160, 120]),
                                "width": 2,
                                "POIName": name,
                                "POICategory": cat,
                            }
                        )
            except Exception:
                pass

        deck = build_mapbox_contours(
            all_polygons=all_polygons,
            selected_polygons=selected_polygons,
            active_index=active_idx,
            view_center=center,
            mapbox_token=mapbox_token,
            opacity=map_settings["opacity"],
            poi_pins=nearby_poi_layer,
            road_paths=road_layer,
        )
        with col_map:
            st.pydeck_chart(deck, width="stretch", height=map_height)
            if not mapbox_token:
                st.info(
                    "Mapbox token not found. Using OpenStreetMap tiles as a fallback. "
                    "Set MAPBOX_API_KEY (or MAPBOX_ACCESS_TOKEN) to restore Mapbox basemap."
                )

    # POI multiselect below the map
    if "options" in locals() and options:
        selected_opts = st.session_state.get("poi_selection", options)
        selected_opts = [opt for opt in selected_opts if opt in options] or options
        updated_opts = st.multiselect(
            "POIs to show",
            options=options,
            default=selected_opts,
            key=f"poi-select-ui-{active_idx}",
        )
        st.session_state.poi_selection = updated_opts
        new_pairs = []
        for opt in updated_opts:
            if "::" in opt:
                cat_val, poi_val = opt.split("::", 1)
                new_pairs.append({"category": cat_val, "poi": poi_val})
        st.session_state.active_poi_choice = {
            "pairs": new_pairs,
            "active_point": (center[0], center[1]) if center else None,
        }

    # Road overlay controls below multiselect
    if roads is not None:
        show_roads_input = st.checkbox(
            "Show roads", value=show_roads_flag, key=f"show-roads-{active_idx}"
        )
        road_cats_input = []
        if show_roads_input:
            all_classes = sorted(roads["POICategory"].dropna().unique())
            default_classes = road_cats_flag or all_classes
            road_cats_input = st.multiselect(
                "Road classes",
                options=all_classes,
                default=default_classes,
                key=f"road-cats-{active_idx}",
            )
        st.session_state.show_roads = show_roads_input
        st.session_state.road_cats = road_cats_input or []

    # Page navigation below multiselect
    nav_cols = st.columns([1, 1, 1], gap="small")
    with nav_cols[0]:
        if st.button(
            "",
            icon=":material/arrow_back_ios:",
            key="nav-prev",
            type="tertiary",
            use_container_width=True,
        ):
            st.session_state.active_poly_idx = (st.session_state.active_poly_idx - 1) % len(
                selected_polygons
            )
            st.session_state.pop("poi_selection", None)
            st.session_state.pop("active_poi_choice", None)
    with nav_cols[1]:
        st.markdown(
            f"<div style='text-align:center; font-weight:600;'>"
            f"{active_idx + 1} / {len(selected_polygons)}</div>",
            unsafe_allow_html=True,
        )
    with nav_cols[2]:
        if st.button(
            "",
            icon=":material/arrow_forward_ios:",
            key="nav-next",
            type="tertiary",
            use_container_width=True,
        ):
            st.session_state.active_poly_idx = (st.session_state.active_poly_idx + 1) % len(
                selected_polygons
            )
            st.session_state.pop("poi_selection", None)
            st.session_state.pop("active_poi_choice", None)

    st.caption(f"Data source: {model_filename}")


if __name__ == "__main__":
    render_app()
