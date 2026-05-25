import os

import numpy as np


DEFAULT_GPKG_PATH = os.path.join("assets", "osm_turkey", "turkey-latest-free.gpkg")
BUILDINGS_LAYER = "gis_osm_buildings_a_free"
ROADS_LAYER = "gis_osm_roads_free"

ACCESS_ROAD_CLASSES = {
    "motorway_link",
    "trunk_link",
    "primary_link",
    "secondary_link",
    "tertiary_link",
}

ROAD_BLOCK_CLASSES = {
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "motorway_link",
    "trunk_link",
    "primary_link",
    "secondary_link",
    "tertiary_link",
}


def _ll_to_grid(lat, lng, bounds, gs):
    lat_range = bounds[1][0] - bounds[0][0]
    lng_range = bounds[1][1] - bounds[0][1]
    if lat_range == 0 or lng_range == 0:
        return 0, 0
    y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
    x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
    return max(0, min(gs - 1, y)), max(0, min(gs - 1, x))


def _paint_disk(mask, cy, cx, radius=1):
    rows, cols = mask.shape
    y0 = max(0, cy - radius)
    y1 = min(rows, cy + radius + 1)
    x0 = max(0, cx - radius)
    x1 = min(cols, cx + radius + 1)
    rr = radius * radius
    for y in range(y0, y1):
        for x in range(x0, x1):
            if (y - cy) * (y - cy) + (x - cx) * (x - cx) <= rr:
                mask[y, x] = True


def _iter_linestring_points(geom):
    if geom is None or geom.is_empty:
        return
    if geom.geom_type == "LineString":
        yield list(geom.coords)
    elif geom.geom_type == "MultiLineString":
        for part in geom.geoms:
            yield list(part.coords)


def _iter_polygon_parts(geom):
    if geom is None or geom.is_empty:
        return
    if geom.geom_type == "Polygon":
        yield geom
    elif geom.geom_type == "MultiPolygon":
        for part in geom.geoms:
            yield part


def _paint_line(mask, points_ll, bounds, radius=1):
    if len(points_ll) < 2:
        return
    grid_pts = [_ll_to_grid(lat, lng, bounds, mask.shape[0]) for lng, lat in points_ll]
    for i in range(1, len(grid_pts)):
        y1, x1 = grid_pts[i - 1]
        y2, x2 = grid_pts[i]
        steps = max(abs(y2 - y1), abs(x2 - x1), 1)
        for step in range(steps + 1):
            t = step / steps
            y = int(round(y1 + (y2 - y1) * t))
            x = int(round(x1 + (x2 - x1) * t))
            _paint_disk(mask, y, x, radius=radius)


def _paint_polygon(mask, geom, bounds):
    try:
        from shapely.geometry import Point
        from shapely.prepared import prep
    except Exception:
        return

    min_lng, min_lat, max_lng, max_lat = geom.bounds
    y_min, x_min = _ll_to_grid(max_lat, min_lng, bounds, mask.shape[0])
    y_max, x_max = _ll_to_grid(min_lat, max_lng, bounds, mask.shape[0])
    y0, y1 = sorted((y_min, y_max))
    x0, x1 = sorted((x_min, x_max))
    y0 = max(0, y0 - 1)
    y1 = min(mask.shape[0] - 1, y1 + 1)
    x0 = max(0, x0 - 1)
    x1 = min(mask.shape[1] - 1, x1 + 1)

    prepared = prep(geom)
    lat_range = bounds[1][0] - bounds[0][0]
    lng_range = bounds[1][1] - bounds[0][1]
    if lat_range == 0 or lng_range == 0:
        return

    for y in range(y0, y1 + 1):
        lat = bounds[1][0] - ((y + 0.5) / mask.shape[0]) * lat_range
        for x in range(x0, x1 + 1):
            lng = bounds[0][1] + ((x + 0.5) / mask.shape[1]) * lng_range
            if prepared.intersects(Point(lng, lat)):
                mask[y, x] = True


def _mark_road_intersections(road_block_mask, road_access_mask):
    rows, cols = road_block_mask.shape
    ys, xs = np.where(road_block_mask)
    for y, x in zip(ys, xs):
        y0 = max(0, y - 1)
        y1 = min(rows, y + 2)
        x0 = max(0, x - 1)
        x1 = min(cols, x + 2)
        if int(np.count_nonzero(road_block_mask[y0:y1, x0:x1])) >= 4:
            road_access_mask[y, x] = True


def fetch_local_osm_masks(bounds, grid_size, gpkg_path=DEFAULT_GPKG_PATH, progress_cb=None):
    """Read local Geofabrik OSM GPKG data and return route constraint masks."""
    if not os.path.exists(gpkg_path):
        return None

    try:
        import pyogrio
    except Exception as exc:
        print(f"[LocalOSM] pyogrio unavailable: {exc}")
        return None

    if progress_cb:
        progress_cb("Yerel OSM bina/yol maskeleri okunuyor...")

    gs = grid_size
    bbox = (bounds[0][1], bounds[0][0], bounds[1][1], bounds[1][0])
    building_mask = np.zeros((gs, gs), dtype=bool)
    road_block_mask = np.zeros((gs, gs), dtype=bool)
    road_access_mask = np.zeros((gs, gs), dtype=bool)

    building_count = 0
    road_count = 0
    access_count = 0

    try:
        buildings = pyogrio.read_dataframe(gpkg_path, layer=BUILDINGS_LAYER, bbox=bbox)
        for geom in buildings.geometry:
            for part in _iter_polygon_parts(geom):
                _paint_polygon(building_mask, part, bounds)
                building_count += 1
    except Exception as exc:
        print(f"[LocalOSM] Building layer skipped: {exc}")

    try:
        roads = pyogrio.read_dataframe(gpkg_path, layer=ROADS_LAYER, bbox=bbox)
        for _, row in roads.iterrows():
            fclass = str(row.get("fclass", "") or "")
            if fclass not in ROAD_BLOCK_CLASSES:
                continue
            radius = 2 if fclass in ("motorway", "trunk", "primary") else 1
            for points in _iter_linestring_points(row.geometry):
                _paint_line(road_block_mask, points, bounds, radius=radius)
                road_count += 1
                if fclass in ACCESS_ROAD_CLASSES:
                    _paint_line(road_access_mask, points, bounds, radius=max(1, radius))
                    access_count += 1
    except Exception as exc:
        print(f"[LocalOSM] Road layer skipped: {exc}")

    _mark_road_intersections(road_block_mask, road_access_mask)

    print(
        "[LocalOSM] buildings=%s road_segments=%s access_segments=%s blocked_cells=%s access_cells=%s"
        % (
            building_count,
            road_count,
            access_count,
            int(np.count_nonzero(building_mask | road_block_mask)),
            int(np.count_nonzero(road_access_mask)),
        )
    )

    return {
        "building_mask": building_mask,
        "road_block_mask": road_block_mask,
        "road_access_mask": road_access_mask,
    }
