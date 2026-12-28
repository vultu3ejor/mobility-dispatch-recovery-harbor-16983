import math

HEARTBEAT_TTL_S = 90
CELL_SIZE = 0.01


def cell_key(lat, lon, cell_size=CELL_SIZE):
    return (math.floor(lat / cell_size), math.floor(lon / cell_size))


def surge_multiplier(supply, demand):
    return 1.0


class SpatialGrid:
    # Degraded baseline. Heartbeats are stored but never swept, so ghost
    # drivers stay in supply forever and surge is flat.

    def __init__(self):
        self.drivers = {}

    def register(self, driver_id, lat, lon, ts):
        self.drivers[driver_id] = {
            "lat": lat, "lon": lon, "last_heartbeat": ts,
            "cell": cell_key(lat, lon),
        }

    def heartbeat(self, driver_id, ts):
        if driver_id in self.drivers:
            self.drivers[driver_id]["last_heartbeat"] = ts

    def ghost_count(self, now, ttl=HEARTBEAT_TTL_S):
        return sum(1 for d in self.drivers.values()
                   if now - d["last_heartbeat"] > ttl)

    def reap_ghosts(self, now, ttl=90):
        return []

    def supply_in_cell(self, cell):
        return sum(1 for d in self.drivers.values() if d["cell"] == cell)

    def surge_for_cell(self, cell, demand):
        return surge_multiplier(self.supply_in_cell(cell), demand)
