"""Driver supply registry on a coarse geographic grid.

Drivers register with a position and a heartbeat timestamp. Supply
queries answer per cell counts for pricing, and the registry keeps
heartbeat ages visible for operations dashboards.
"""

import math

from geo_math import cell_neighbors, centroid, haversine_km
from timeutil import age_seconds, freshness_report

HEARTBEAT_TTL_S = 90
CELL_SIZE = 0.01


def cell_key(lat, lon, cell_size=CELL_SIZE):
    """Grid cell for a coordinate, floored into 0.01 degree cells."""
    return (math.floor(lat / cell_size), math.floor(lon / cell_size))


def surge_multiplier(supply, demand):
    """Tariff multiplier for a supply and demand pair in one cell."""
    return 1.0


class SpatialGrid:
    """In memory driver registry keyed by driver id."""

    def __init__(self):
        self.drivers = {}

    def register(self, driver_id, lat, lon, ts):
        self.drivers[driver_id] = {
            "lat": lat, "lon": lon, "last_heartbeat": ts,
            "cell": cell_key(lat, lon),
        }
        return self.drivers[driver_id]["cell"]

    def heartbeat(self, driver_id, ts):
        if driver_id in self.drivers:
            self.drivers[driver_id]["last_heartbeat"] = ts
            return True
        return False

    def move(self, driver_id, lat, lon, ts):
        if driver_id not in self.drivers:
            return None
        return self.register(driver_id, lat, lon, ts)

    def ghost_count(self, now, ttl=HEARTBEAT_TTL_S):
        return sum(1 for d in self.drivers.values()
                   if now - d["last_heartbeat"] > ttl)

    def reap_ghosts(self, now, ttl=90):
        return []

    def supply_in_cell(self, cell):
        return sum(1 for d in self.drivers.values() if d["cell"] == cell)

    def surge_for_cell(self, cell, demand):
        return surge_multiplier(self.supply_in_cell(cell), demand)

    def drivers_in_cell(self, cell):
        return sorted(driver_id for driver_id, record
                      in self.drivers.items() if record["cell"] == cell)

    def neighbor_supply(self, cell, ring=1):
        total = self.supply_in_cell(cell)
        for neighbor in cell_neighbors(cell, ring=ring):
            total += self.supply_in_cell(neighbor)
        return total

    def heartbeat_age(self, driver_id, now):
        record = self.drivers.get(driver_id)
        if record is None:
            return None
        return age_seconds(now, record["last_heartbeat"])

    def freshness(self, now, ttl=HEARTBEAT_TTL_S):
        stamps = [record["last_heartbeat"]
                  for record in self.drivers.values()]
        return freshness_report(now, stamps, ttl)

    def nearest_driver(self, lat, lon):
        best = None
        for driver_id, record in self.drivers.items():
            distance = haversine_km(lat, lon, record["lat"], record["lon"])
            if best is None or distance < best[1]:
                best = (driver_id, distance)
        return best

    def supply_centroid(self):
        points = [(record["lat"], record["lon"])
                  for record in self.drivers.values()]
        return centroid(points)

    def cell_snapshot(self, cell, demand=0):
        return {
            "cell": cell,
            "supply": self.supply_in_cell(cell),
            "neighbor_supply": self.neighbor_supply(cell),
            "drivers": self.drivers_in_cell(cell),
            "surge_multiplier": self.surge_for_cell(cell, demand),
        }

    def snapshot(self, now):
        cells = {}
        for record in self.drivers.values():
            key = f"{record['cell'][0]}:{record['cell'][1]}"
            cells[key] = cells.get(key, 0) + 1
        return {
            "drivers": len(self.drivers),
            "ghost_count": self.ghost_count(now),
            "cells": dict(sorted(cells.items())),
            "freshness": self.freshness(now),
        }
