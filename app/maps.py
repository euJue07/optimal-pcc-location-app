from __future__ import annotations

import hashlib
from typing import Callable, Iterable, List, Optional, Tuple

import pydeck as pdk
from shapely.prepared import prep

from .config import LEAFMAP_TILES, MAPBOX_STYLE
from .hulls import compute_concave_hulls, to_geodataframe


# Simple haversine distance in kilometers
def haversine_km(lon1, lat1, lon2, lat2):
    from math import asin, cos, radians, sin, sqrt

    lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    c = 2 * asin(sqrt(a))
    return 6371 * c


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

    view = pdk.ViewState(latitude=center_lat, longitude=center_lon, zoom=11, pitch=0, bearing=0)
    layers = [layer for layer in (tile_layer, heat_layer, scatter_layer) if layer is not None]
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
        bounds = compute_concave_hulls(gdf, min_score=min_score, alpha=alpha, score_col="Score")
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
    max_score = float(score_df["Score"].max())
    gdf = to_geodataframe(score_df)

    levels = {}
    all_polygons = []
    thresholds_list = list(thresholds)
    total_levels = len(thresholds_list)
    if progress_callback:
        progress_callback(0, total_levels)
    parent_regions: List[dict] = [{"id": "root", "indices": gdf.index}]
    for level_idx, min_score in enumerate(thresholds_list, start=1):
        if max_score < min_score:
            if progress_callback:
                progress_callback(level_idx, total_levels)
            continue

        level_polys = []
        next_parent_regions: List[dict] = []
        for parent in parent_regions:
            parent_indices = parent.get("indices")
            if parent_indices is None or len(parent_indices) == 0:
                continue
            parent_gdf = gdf.loc[parent_indices]
            bounds = compute_concave_hulls(
                parent_gdf, min_score=min_score, alpha=alpha, score_col="Score"
            )
            if bounds.empty:
                continue

            for geom in bounds.geometry:
                if geom is None or geom.is_empty:
                    continue

                prepared = prep(geom)
                inside_mask = parent_gdf.geometry.apply(prepared.covers)
                if not inside_mask.any():
                    continue
                inside_idx = parent_gdf.index[inside_mask]
                inside_points = parent_gdf.loc[inside_idx]
                if inside_points.empty:
                    continue

                coordinates = [list(coord) for coord in geom.exterior.coords]
                max_score_poly = inside_points["Score"].max() if not inside_points.empty else 0.0
                coord_signature = tuple((round(x, 6), round(y, 6)) for x, y in coordinates)
                signature_bytes = repr((round(min_score, 6), coord_signature, parent.get("id"))).encode(
                    "utf-8"
                )
                poly_id = hashlib.sha1(signature_bytes).hexdigest()
                poly_record = {
                    "threshold": min_score,
                    "max_score": max_score_poly,
                    "coordinates": coordinates,
                    "geom": geom,
                    "parent_id": parent.get("id"),
                    "id": poly_id,
                }
                level_polys.append(poly_record)
                all_polygons.append(
                    {
                        "coordinates": coordinates,
                        "threshold": min_score,
                        "parent_id": parent.get("id"),
                        "id": poly_id,
                    }
                )
                next_parent_regions.append({"id": poly_id, "indices": inside_idx})

        levels[min_score] = level_polys
        if next_parent_regions:
            parent_regions = next_parent_regions
        elif not parent_regions:
            parent_regions = [{"id": "root", "indices": gdf.index}]

        if progress_callback:
            progress_callback(level_idx, total_levels)

    selected = select_distinct_polygons(levels, k=k)

    selected.sort(
        key=lambda poly: (
            -float(poly.get("max_score", 0.0)),
            -float(poly.get("threshold", 0.0)),
            poly.get("centroid", (0.0, 0.0))[1],
            poly.get("centroid", (0.0, 0.0))[0],
        )
    )

    # Remove non-serializable geometry before returning to pydeck
    selected_clean = []
    for rank, poly in enumerate(selected):
        selected_clean.append(
            {
                "coordinates": poly["coordinates"],
                "threshold": poly["threshold"],
                "max_score": poly["max_score"],
                "centroid": poly.get("centroid"),
                "parent_id": poly.get("parent_id"),
                "id": poly.get("id"),
                "rank": rank,
            }
        )
    return all_polygons, selected_clean


def build_mapbox_contours(
    all_polygons: List[dict],
    selected_polygons: List[dict],
    active_index: int = 0,
    view_center: Optional[tuple] = None,
    mapbox_token: Optional[str] = None,
    opacity: float = 0.28,
    poi_pins: Optional[list] = None,
    road_paths: Optional[list] = None,
    transport_pins: Optional[list] = None,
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

    active = (
        [selected_polygons[active_index]] if 0 <= active_index < len(selected_polygons) else []
    )

    layers = []
    if tile_layer is not None:
        layers.append(tile_layer)

    base_alpha = int(max(0, min(255, opacity * 255)))
    layers.append(
        pdk.Layer(
            "PolygonLayer",
            data=all_polygons,
            get_polygon="coordinates",
            filled=True,
            get_fill_color=[66, 133, 244, base_alpha],
            stroked=False,
        )
    )

    text_layer = None
    if active:
        active_alpha = min(255, base_alpha + 40)
        layers.append(
            pdk.Layer(
                "PolygonLayer",
                data=active,
                get_polygon="coordinates",
                filled=True,
                get_fill_color=[66, 133, 244, active_alpha],
                stroked=True,
                get_line_color=[66, 133, 244, 200],
                line_width_min_pixels=2,
            )
        )
    if poi_pins:
        poi_icon = {
            "url": "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='24' height='24' fill='%234285F4'><path d='M12 2c-3.3 0-6 2.6-6 5.8 0 4.4 6 11.2 6 11.2s6-6.8 6-11.2C18 4.6 15.3 2 12 2zm0 8.2c-1.3 0-2.4-1-2.4-2.4 0-1.3 1.1-2.4 2.4-2.4 1.4 0 2.4 1.1 2.4 2.4 0 1.4-1 2.4-2.4 2.4z'/></svg>",
            "width": 24,
            "height": 24,
            "anchorY": 24,
            "anchorX": 12,
        }
        layers.append(
            pdk.Layer(
                "IconLayer",
                data=poi_pins,
                get_icon="icon_data",
                get_position="coordinates",
                size_scale=6,
                get_size=4,
                pickable=True,
            )
        )
    if road_paths:
        layers.append(
            pdk.Layer(
                "PathLayer",
                data=road_paths,
                get_path="path",
                get_color="color",
                get_width="width",
                width_scale=1,
                width_min_pixels=1,
                pickable=True,
                auto_highlight=True,
            )
        )
    if transport_pins:
        layers.append(
            pdk.Layer(
                "IconLayer",
                data=transport_pins,
                get_icon="icon_data",
                get_position="coordinates",
                size_scale=6,
                get_size=4,
                pickable=True,
            )
        )
    tooltip_cfg = None
    if road_paths or poi_pins or transport_pins:
        tooltip_cfg = {
            "html": "{tooltip}",
            "style": {
                "backgroundColor": "#1e1e1e",
                "color": "#ffffff",
                "fontSize": "12px",
                "borderRadius": "6px",
            },
        }

    return pdk.Deck(
        layers=layers,
        initial_view_state=view,
        map_style=map_style,
        map_provider="mapbox" if mapbox_token else None,
        api_keys={"mapbox": mapbox_token} if mapbox_token else None,
        tooltip=tooltip_cfg,
        description="Legend: Blue polygons = score contours; Colored pins = nearby selected POIs",
    )
