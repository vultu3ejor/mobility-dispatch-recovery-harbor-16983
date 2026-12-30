"""Geographic arithmetic for dispatch distances and grid walks.

Cell assignment itself belongs to spatial_grid. This module covers
distances, bearings, bounding boxes, and neighbor enumeration that
the grid and the quote endpoint share.
"""

import math

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1, lon1, lat2, lon2):
    """Great circle distance between two points in kilometers."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (math.sin(dphi / 2.0) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2)
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1, lon1, lat2, lon2):
    """Initial bearing from the first point to the second, 0 to 360."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    x = math.sin(dlambda) * math.cos(phi2)
    y = (math.cos(phi1) * math.sin(phi2)
         - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda))
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def bounding_box(lat, lon, radius_km):
    """Lat/lon box that contains the circle around a point."""
    lat_delta = math.degrees(radius_km / EARTH_RADIUS_KM)
    cos_lat = max(0.01, math.cos(math.radians(lat)))
    lon_delta = math.degrees(radius_km / (EARTH_RADIUS_KM * cos_lat))
    return {
        "min_lat": max(-90.0, lat - lat_delta),
        "max_lat": min(90.0, lat + lat_delta),
        "min_lon": max(-180.0, lon - lon_delta),
        "max_lon": min(180.0, lon + lon_delta),
    }


def cell_neighbors(cell, ring=1):
    """Cells in the square ring around a cell, center excluded."""
    row, col = cell
    cells = []
    for drow in range(-ring, ring + 1):
        for dcol in range(-ring, ring + 1):
            if drow == 0 and dcol == 0:
                continue
            cells.append((row + drow, col + dcol))
    return cells


def interpolate(lat1, lon1, lat2, lon2, fraction):
    """Linear point between two coordinates for route previews."""
    clamped = max(0.0, min(1.0, fraction))
    return (lat1 + (lat2 - lat1) * clamped,
            lon1 + (lon2 - lon1) * clamped)


def route_length_km(points):
    """Sum of leg distances along an ordered list of points."""
    total = 0.0
    for (lat1, lon1), (lat2, lon2) in zip(points, points[1:]):
        total += haversine_km(lat1, lon1, lat2, lon2)
    return total


def centroid(points):
    """Mean coordinate of a point list, or None for an empty list."""
    if not points:
        return None
    lat = sum(point[0] for point in points) / len(points)
    lon = sum(point[1] for point in points) / len(points)
    return (lat, lon)


def eta_minutes(distance_km, speed_kmh=28.0):
    if speed_kmh <= 0:
        raise ValueError("speed_kmh must be positive")
    return distance_km / speed_kmh * 60.0
