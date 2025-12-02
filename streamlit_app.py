"""
Interactive PCC location explorer.

Adjust category and subfactor weights from the notebook to recompute scores
and visualize a heatmap of candidate points.
"""

from __future__ import annotations

import streamlit as st
from shapely.geometry import Polygon
from shapely.prepared import prep

from app.config import get_mapbox_token, load_environment
from app.data_loader import (
    load_boundaries,
    load_inputs,
    load_poi_catalog,
    load_roads,
    load_transportation,
)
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
    points_cache = st.session_state.setdefault("model_points_cache", {})
    gdf_cache_key = model_filename or f"rows-{len(model_data)}"
    if city_df is not None and not city_df.empty:
        try:
            import geopandas as gpd

            points_gdf = points_cache.get("gdf")
            if points_cache.get("key") != gdf_cache_key or points_gdf is None:
                points_gdf = gpd.GeoDataFrame(
                    model_data.copy(),
                    geometry=gpd.points_from_xy(
                        model_data["Longitude"], model_data["Latitude"]
                    ),
                    crs="EPSG:4326",
                )
                points_cache["key"] = gdf_cache_key
                points_cache["gdf"] = points_gdf

            region_geometry = city_df
            points_for_filter = points_gdf
            if region_geometry.crs and points_for_filter.crs != region_geometry.crs:
                points_for_filter = points_for_filter.to_crs(region_geometry.crs)
            elif not region_geometry.crs:
                region_geometry = region_geometry.set_crs(points_for_filter.crs, allow_override=True)

            try:
                joined = gpd.sjoin(
                    points_for_filter[["geometry"]],
                    region_geometry[["geometry"]],
                    how="inner",
                    predicate="within",
                )
                matched_idx = joined.index.unique()
            except Exception:
                target_geom = region_geometry.geometry.unary_union
                if target_geom.is_empty:
                    matched_idx = points_for_filter.iloc[0:0].index
                else:
                    minx, miny, maxx, maxy = target_geom.bounds
                    candidates = points_for_filter.cx[minx:maxx, miny:maxy]
                    prepared_geom = prep(target_geom)
                    matched_idx = candidates[
                        candidates.geometry.apply(prepared_geom.covers)
                    ].index

            working_data = model_data.loc[matched_idx]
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

    try:
        transport = load_transportation()
    except FileNotFoundError:
        transport = None
    except Exception as exc:  # pragma: no cover - surfaced in UI
        transport = None
        st.info(f"Transportation overlay unavailable: {exc}")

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
    weight_signature = (
        tuple(sorted(category_values.items())),
        tuple(sorted(subfactor_values.items())),
    )
    poly_key = (
        model_filename,
        active_filter_label,
        tuple(map_settings["contour_thresholds"]),
        float(map_settings["alpha"]),
        weight_signature,
    )
    polygon_cache = st.session_state.setdefault("polygon_cache", {})

    def _missing_metadata(polygons: list[dict]) -> bool:
        if not polygons:
            return False
        return any(not poly.get("id") or "rank" not in poly for poly in polygons)

    cache_entry = polygon_cache.get(poly_key)
    all_polygons = None
    selected_polygons = None
    if cache_entry:
        candidate_all, candidate_selected = cache_entry
        if _missing_metadata(candidate_selected) or _missing_metadata(candidate_all):
            polygon_cache.pop(poly_key, None)
        else:
            all_polygons, selected_polygons = candidate_all, candidate_selected

    if all_polygons is None or selected_polygons is None:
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

    if not selected_polygons or not all_polygons:
        st.warning("No polygons available at the selected thresholds.")
        st.session_state.pop("active_polygon_id", None)
        st.session_state.pop("active_poly_idx", None)
        st.session_state.pop("active_polygon_rank", None)
        st.caption(f"Data source: {model_filename}")
        return

    with st.spinner("Updating map view..."):
        polygon_order = [poly.get("id") or f"poly-{idx}" for idx, poly in enumerate(selected_polygons)]
        stored_order = st.session_state.get("polygon_order")
        if stored_order is None or tuple(polygon_order) != stored_order:
            st.session_state["polygon_order"] = tuple(polygon_order)
            st.session_state.pop("poi_selection", None)
            st.session_state.pop("active_poi_choice", None)
            st.session_state["active_polygon_id"] = polygon_order[0]
        active_poly_id = st.session_state.get("active_polygon_id")
        if active_poly_id not in polygon_order:
            active_poly_id = polygon_order[0]
            st.session_state["active_polygon_id"] = active_poly_id

        id_to_idx = {poly.get("id"): idx for idx, poly in enumerate(selected_polygons)}
        active_idx = id_to_idx.get(active_poly_id, 0)
        st.session_state.active_poly_idx = active_idx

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
        if st.session_state.get("last_polygon_id") != active_poly_id:
            st.session_state.pop("active_poi_choice", None)
            st.session_state.pop("poi_selection", None)
        st.session_state.last_polygon_id = active_poly_id

        nearby_poi_layer = []
        road_layer = []
        show_roads_flag = st.session_state.get("show_roads", False)
        road_cats_flag = st.session_state.get("road_cats", [])
        show_transpo_flag = st.session_state.get("show_transpo", False)
        transpo_cats_flag = st.session_state.get("transpo_cats", [])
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
                    breakdown = contribution_breakdown(
                        working_data.loc[top_row_id], weights, limit=10
                    )
                    breakdown["Category"] = breakdown["POI"].map(poi_lookup)
                    total_val = breakdown["Weighted Value"].sum() or 1.0
                    contribution_lookup = breakdown.set_index("POI")["Weighted Value"].to_dict()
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
                                    lambda r: haversine_km(
                                        center[0], center[1], r["lon"], r["lat"]
                                    ),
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
                                label_text = getattr(row, "label", "") or ""
                                dist_value = float(row.dist_km)
                                if dist_value < 1:
                                    dist_display = f"{dist_value * 1000:.0f} m"
                                else:
                                    dist_display = f"{dist_value:.1f} km"
                                tooltip_html = (
                                    f"<b>{row.category}</b> / {row.poi}"
                                    f"<br><small>{label_text}</small>"
                                    f"<br><small>{dist_display} · {row.lat:.4f}, {row.lon:.4f}</small>"
                                )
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
                                        "category": row.category,
                                        "poi": row.poi,
                                        "label": getattr(row, "label", "") or "",
                                        "lat": f"{row.lat:.4f}",
                                        "lon": f"{row.lon:.4f}",
                                        "dist_km": f"{row.dist_km:.1f}",
                                        "tooltip": tooltip_html,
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
                        if geom is None or geom.is_empty:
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
                                "tooltip": f"<b>{name}</b><br><small>{cat or ''}</small>",
                            }
                        )
            except Exception:
                pass

        transport_layer = []
        if show_transpo_flag and transport is not None and center:
            transpo_cats_use = transpo_cats_flag or sorted(
                transport["POICategory"].dropna().unique()
            )
            try:
                subset = transport[transport["POICategory"].isin(transpo_cats_use)].copy()
                active_shape = Polygon(active_poly["coordinates"])
                minx, miny, maxx, maxy = active_shape.bounds
                subset = subset.cx[minx:maxx, miny:maxy]
                if not subset.empty:
                    for geom, cat, name in zip(
                        subset.geometry, subset["POICategory"], subset["POIName"]
                    ):
                        if geom is None or geom.is_empty:
                            continue
                        centroid = geom.centroid
                        transport_layer.append(
                            {
                                "coordinates": [centroid.x, centroid.y],
                                "icon_data": {
                                    "url": "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='20' height='20' fill='%238944EA'><path d='M12 2C8.1 2 5 5.2 5 9.1c0 4.7 7 12.9 7 12.9s7-8.2 7-12.9C19 5.2 15.9 2 12 2zm0 9c-1.8 0-3.2-1.4-3.2-3.2 0-1.8 1.4-3.2 3.2-3.2 1.8 0 3.2 1.4 3.2 3.2 0 1.8-1.4 3.2-3.2 3.2z'/></svg>",
                                    "width": 20,
                                    "height": 20,
                                    "anchorY": 20,
                                    "anchorX": 10,
                                },
                                "tooltip": f"<b>{name}</b><br><small>{cat or ''}</small>",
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
            transport_pins=transport_layer,
        )
        with col_map:
            st.pydeck_chart(deck, width="stretch", height=map_height)
            if not mapbox_token:
                st.info(
                    "Mapbox token not found. Using OpenStreetMap tiles as a fallback. "
                    "Set MAPBOX_API_KEY (or MAPBOX_ACCESS_TOKEN) to restore Mapbox basemap."
                )

    # Unified layer selection below the map
    layer_options = []
    layer_defaults = []
    poi_layers = []
    if "options" in locals() and options:
        contrib_lookup = locals().get("contribution_lookup", {})
        for opt in options:
            label = opt.replace("::", " · ")
            key = f"poi::{opt}"
            raw_key = opt.replace("::", "_")
            contribution_value = contrib_lookup.get(raw_key, None)
            if contribution_value is not None:
                scaled_val = contribution_value * 100
                if f"{scaled_val:.1f}" == "0.0":
                    continue
                label_with_score = f"{label} ({scaled_val:.1f})"
            else:
                label_with_score = f"{label}"
            layer_options.append((label_with_score, key, "poi", opt))
        poi_layers = [entry[3] for entry in layer_options if entry[2] == "poi"]
        layer_defaults.extend([entry[1] for entry in layer_options if entry[2] == "poi"])
    road_layers = []
    if roads is not None and not roads.empty:
        all_classes = sorted(roads["POICategory"].dropna().unique())
        for cat in all_classes:
            label = f"Road · {cat.replace('_', ' ').title()}"
            key = f"road::{cat}"
            column_name = f"Road_{cat.replace('_', ' ').title().replace(' ', '')}"
            value = 0.0
            if 'top_row_id' in locals():
                value = working_data.loc[top_row_id].get(column_name, 0.0)
                if column_name in weights.index:
                    value = value * weights.loc[column_name]
            scaled_val = value * 100
            if 'top_row_id' in locals() and f"{scaled_val:.1f}" == "0.0":
                continue
            display_label = f"{label} ({scaled_val:.1f})" if 'top_row_id' in locals() else label
            layer_options.append((display_label, key, "road", cat))
        road_layers = all_classes
        layer_defaults.extend([f"road::{cat}" for cat in road_layers])
    transpo_layers = []
    if transport is not None and not transport.empty:
        all_transpo = sorted(transport["POICategory"].dropna().unique())
        for cat in all_transpo:
            label = f"Transport · {cat.replace('_', ' ').title()}"
            key = f"transpo::{cat}"
            column_name = f"Transpo_{cat.replace('_', ' ').title().replace(' ', '')}"
            value = 0.0
            if 'top_row_id' in locals():
                value = working_data.loc[top_row_id].get(column_name, 0.0)
                if column_name in weights.index:
                    value = value * weights.loc[column_name]
            scaled_val = value * 100
            if 'top_row_id' in locals() and f"{scaled_val:.1f}" == "0.0":
                continue
            display_label = f"{label} ({scaled_val:.1f})" if 'top_row_id' in locals() else label
            layer_options.append((display_label, key, "transpo", cat))
        transpo_layers = all_transpo
        layer_defaults.extend([f"transpo::{cat}" for cat in transpo_layers])

    selected_layers = st.session_state.get("selected_layers")
    valid_keys = [item[1] for item in layer_options]
    if not selected_layers:
        selected_layers = layer_defaults
    selected_layers = [key for key in (selected_layers or []) if key in valid_keys] or layer_defaults

    if layer_options:
        labels = [item[0] for item in layer_options]
        keys = [item[1] for item in layer_options]
        label_to_key = dict(zip(labels, keys))
        key_to_label = dict(zip(keys, labels))
        selected_labels = [key_to_label[k] for k in selected_layers if k in key_to_label]
        updated_labels = st.multiselect(
            "Layers to show",
            options=labels,
            default=selected_labels,
            key=f"layer-select-{active_idx}",
            help="Toggle POI drivers, road overlays, and transportation pins from a single control",
        )
        st.session_state.selected_layers = [label_to_key[lbl] for lbl in updated_labels]
    else:
        st.session_state.selected_layers = []

    selected_layers = st.session_state.get("selected_layers", [])
    active_poi_keys = [entry[3] for entry in layer_options if entry[1] in selected_layers and entry[2] == "poi"]
    active_road_cats = {entry[3] for entry in layer_options if entry[1] in selected_layers and entry[2] == "road"}
    active_transpo_cats = {entry[3] for entry in layer_options if entry[1] in selected_layers and entry[2] == "transpo"}

    # Update POI selection based on unified layers
    if "options" in locals() and options:
        selected_opts = active_poi_keys or options
        new_pairs = []
        for opt in selected_opts:
            if "::" in opt:
                cat_val, poi_val = opt.split("::", 1)
                new_pairs.append({"category": cat_val, "poi": poi_val})
        st.session_state.active_poi_choice = {
            "pairs": new_pairs,
            "active_point": (center[0], center[1]) if center else None,
        }

    st.session_state.show_roads = bool(active_road_cats)
    st.session_state.road_cats = list(active_road_cats)
    st.session_state.show_transpo = bool(active_transpo_cats)
    st.session_state.transpo_cats = list(active_transpo_cats)

    # Page navigation below multiselect
    nav_cols = st.columns([1, 1, 1], gap="small")
    polygon_order = list(st.session_state.get("polygon_order", ()))
    total_pages = len(polygon_order)
    with nav_cols[0]:
        if st.button(
            "",
            icon=":material/arrow_back_ios:",
            key="nav-prev",
            type="tertiary",
            use_container_width=True,
        ):
            if total_pages:
                current_id = st.session_state.get("active_polygon_id", polygon_order[0])
                if current_id not in polygon_order:
                    current_id = polygon_order[0]
                current_idx = polygon_order.index(current_id)
                new_idx = (current_idx - 1) % total_pages
                new_id = polygon_order[new_idx]
                st.session_state["active_polygon_id"] = new_id
                st.session_state.active_poly_idx = id_to_idx.get(new_id, new_idx)
                st.session_state.pop("poi_selection", None)
                st.session_state.pop("active_poi_choice", None)
    with nav_cols[1]:
        current_position = polygon_order.index(st.session_state.get("active_polygon_id")) + 1
        st.markdown(
            f"<div style='text-align:center; font-weight:600;'>"
            f"{current_position} / {total_pages}</div>",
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
            if total_pages:
                current_id = st.session_state.get("active_polygon_id", polygon_order[0])
                if current_id not in polygon_order:
                    current_id = polygon_order[0]
                current_idx = polygon_order.index(current_id)
                new_idx = (current_idx + 1) % total_pages
                new_id = polygon_order[new_idx]
                st.session_state["active_polygon_id"] = new_id
                st.session_state.active_poly_idx = id_to_idx.get(new_id, new_idx)
                st.session_state.pop("poi_selection", None)
                st.session_state.pop("active_poi_choice", None)

    st.caption(f"Data source: {model_filename}")


if __name__ == "__main__":
    render_app()
