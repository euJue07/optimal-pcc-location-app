from __future__ import annotations

from typing import Callable, Iterable, List, Optional, Tuple

import pydeck as pdk

from .config import LEAFMAP_TILES, MAPBOX_STYLE
from .hulls import compute_concave_hulls, to_geodataframe


def build_pydeck_map(
    score_df,
    top_rows,
    threshold: float,
    mapbox_token: Optional[str] = None,
) -> pdk.Deck:
    """Create a pydeck map with heatmap + highlighted top points."""
    center_lat = float(score_df["Latitude"].mean())
    center_lon = float(score_df["Longitude"].mean())

    heat_layer = pdk.Layer(
        "HeatmapLayer",
        data=score_df,
        get_position="[Longitude, Latitude]",
        get_weight="Score",
        threshold=0.0,
        radius_pixels=45,
    )

    highlight = top_rows[top_rows["Score"] >= threshold]
    scatter_layer = pdk.Layer(
        "ScatterplotLayer",
        data=highlight,
        get_position="[Longitude, Latitude]",
        get_color="[200, 30, 0, 180]",
        get_radius=70,
    )

    tile_layer = None
    map_style = MAPBOX_STYLE if mapbox_token else None
    if not mapbox_token:
        tile_layer = pdk.Layer(
            "TileLayer",
            data="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            min_zoom=0,
            max_zoom=19,
            tile_size=256,
        )

    view = pdk.ViewState(
        latitude=center_lat, longitude=center_lon, zoom=11, pitch=0, bearing=0
    )
    layers = [
        layer for layer in (tile_layer, heat_layer, scatter_layer) if layer is not None
    ]
    return pdk.Deck(
        layers=layers,
        initial_view_state=view,
        map_style=map_style,
        tooltip={"text": "Score: {Score}"},
    )


def build_leafmap_map(
    score_df,
    thresholds: Iterable[float],
    alpha: float = 450.0,
    tiles: str = LEAFMAP_TILES,
):
    """Create a leafmap map with stacked concave hull overlays (contours)."""
    import leafmap.foliumap as leafmap

    max_score = float(score_df["Score"].max())
    gdf = to_geodataframe(score_df)

    m = leafmap.Map(tiles=tiles)

    style = {"stroke": False, "fillColor": "#4285F4", "fillOpacity": 0.15}
    for min_score in thresholds:
        if max_score < min_score:
            continue
        bounds = compute_concave_hulls(
            gdf, min_score=min_score, alpha=alpha, score_col="Score"
        )
        if bounds.empty:
            continue
        m.add_gdf(bounds, style=style, layer_name=f"Score ≥ {min_score:.3f}")
    m.add_layer_control()
    return m


def select_distinct_polygons(levels, k=50):
    """
    Select up to k polygons across contour levels, ensuring
    polygons DO NOT overlap with previously selected ones.

    levels: dict mapping threshold → list of shapely polygons
            (highest threshold first)
    k: number of polygons desired

    Returns:
        List of distinct non-overlapping polygon dicts.
    """
    selected = []
    remaining = k

    # Ensure sorted high → low
    sorted_levels = sorted(levels.items(), key=lambda x: -x[0])

    for threshold, polygon_list in sorted_levels:
        if remaining <= 0:
            break

        # Filter out polygons overlapping any already selected
        non_overlapping = []
        for poly in polygon_list:
            if all(not poly["geom"].intersects(sel["geom"]) for sel in selected):
                non_overlapping.append(poly)

        # Take only the required number
        take = non_overlapping[:remaining]
        selected.extend(take)
        remaining -= len(take)

    # Add centroid (lon, lat) for each selected polygon
    for poly in selected:
        c = poly["geom"].centroid
        poly["centroid"] = (c.x, c.y)

    return selected


def prepare_mapbox_polygons(
    score_df,
    thresholds: Iterable[float],
    alpha: float = 450.0,
    k: int = 50,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Tuple[List[dict], List[dict]]:
    """Compute polygons per threshold and select distinct shapes for mapbox rendering.

    Returns:
        all_polygons: every polygon across thresholds (for stacked rendering)
        selected_clean: distinct/non-overlapping polygons with centroids (for navigation/highlight)
    """
    import geopandas as gpd

    max_score = float(score_df["Score"].max())
    gdf = to_geodataframe(score_df)

    levels = {}
    all_polygons = []
    thresholds_list = list(thresholds)
    total_levels = len(thresholds_list)
    if progress_callback:
        progress_callback(0, total_levels)
    for idx, min_score in enumerate(thresholds_list, start=1):
        if max_score < min_score:
            if progress_callback:
                progress_callback(idx, total_levels)
            continue

        bounds = compute_concave_hulls(
            gdf, min_score=min_score, alpha=alpha, score_col="Score"
        )
        if bounds.empty:
            if progress_callback:
                progress_callback(idx, total_levels)
            continue

        level_polys = []
        for geom in bounds.geometry:
            if geom is None or geom.is_empty:
                continue

            inside = gdf[gdf.geometry.within(geom)]
            max_score_poly = inside["Score"].max() if not inside.empty else 0.0

            level_polys.append(
                {
                    "threshold": min_score,
                    "max_score": max_score_poly,
                    "coordinates": [list(coord) for coord in geom.exterior.coords],
                    "geom": geom,
                }
            )

        levels[min_score] = level_polys
        for poly in level_polys:
            all_polygons.append(
                {
                    "coordinates": poly["coordinates"],
                    "threshold": poly["threshold"],
                }
            )
        if progress_callback:
            progress_callback(idx, total_levels)

    selected = select_distinct_polygons(levels, k=k)
    # Remove non-serializable geometry before returning to pydeck
    selected_clean = []
    for poly in selected:
        selected_clean.append(
            {
                "coordinates": poly["coordinates"],
                "threshold": poly["threshold"],
                "max_score": poly["max_score"],
                "centroid": poly.get("centroid"),
            }
        )
    return all_polygons, selected_clean


def build_mapbox_contours(
    all_polygons: List[dict],
    selected_polygons: List[dict],
    active_index: int = 0,
    view_center: Optional[tuple] = None,
    mapbox_token: Optional[str] = None,
):
    """Create a pydeck map with stacked polygon contours on Mapbox (or OSM fallback)."""
    if not all_polygons:
        raise ValueError("No polygons provided for Mapbox contour rendering.")

    tile_layer = None
    map_style = MAPBOX_STYLE if mapbox_token else None
    if not mapbox_token:
        tile_layer = pdk.Layer(
            "TileLayer",
            data="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            min_zoom=0,
            max_zoom=19,
            tile_size=256,
        )

    if view_center:
        center_lon, center_lat = view_center
    else:
        centroids = [p["centroid"] for p in selected_polygons if p.get("centroid")]
        if centroids:
            center_lat = sum(c[1] for c in centroids) / len(centroids)
            center_lon = sum(c[0] for c in centroids) / len(centroids)
        else:
            center_lat = 0
            center_lon = 0
    view = pdk.ViewState(latitude=center_lat, longitude=center_lon, zoom=11, pitch=0, bearing=0)

    active = [selected_polygons[active_index]] if 0 <= active_index < len(selected_polygons) else []

    layers = []
    if tile_layer is not None:
        layers.append(tile_layer)

    layers.append(
        pdk.Layer(
            "PolygonLayer",
            data=all_polygons,
            get_polygon="coordinates",
            filled=True,
            get_fill_color=[66, 133, 244, 70],
            stroked=False,
        )
    )

    if active:
        layers.append(
            pdk.Layer(
                "PolygonLayer",
                data=active,
                get_polygon="coordinates",
                filled=True,
                get_fill_color=[66, 133, 244, 110],
                stroked=True,
                get_line_color=[66, 133, 244, 200],
                line_width_min_pixels=2,
            )
        )
        # Highlight centroid as a point marker
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                data=[
                    {
                        "lon": active[0]["centroid"][0],
                        "lat": active[0]["centroid"][1],
                    }
                ],
                get_position="[lon, lat]",
                get_fill_color=[255, 140, 0, 180],
                get_radius=80,
            )
        )
    return pdk.Deck(
        layers=layers,
        initial_view_state=view,
        map_style=map_style,
        tooltip=None,
    )
