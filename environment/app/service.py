import random

from dispatch_api import DispatchApi
from fare_reconciler import FareReconciler
from gps_ingestor import GpsIngestor
from spatial_grid import SpatialGrid, cell_key

NOW = 1700000000


def build_outage(seed=416983):
    rng = random.Random(seed)
    pings = []
    for i in range(4000):
        ping = {"driver_id": f"d{i % 180:03d}",
                "lat": 31.20 + rng.random() * 0.10,
                "lon": 121.45 + rng.random() * 0.10,
                "ts": NOW - rng.randint(0, 120)}
        if i % 20 == 0:
            ping["lat"] = float("nan")
        elif i % 20 == 1:
            ping["lat"] = 0.0
            ping["lon"] = 0.0
        elif i % 20 == 2:
            ping["lat"] = 91.5
        elif i % 20 == 3:
            ping["ts"] = NOW - 3600
        pings.append(ping)
    drivers = []
    for i in range(180):
        ghost = i < 60
        drivers.append({"driver_id": f"d{i:03d}",
                        "lat": 31.20 + (i % 10) * 0.01,
                        "lon": 121.45 + (i // 10) * 0.01,
                        "last_heartbeat": NOW - 400 if ghost else NOW - 10})
    trips = [{"trip_id": f"t{i:04d}",
              "amount_cents": 800 + (i * 37) % 4200} for i in range(600)]
    return pings, drivers, trips


def run_recovery(seed=416983):
    pings, drivers, trips = build_outage(seed)
    ingestor = GpsIngestor(now=NOW)
    batch = ingestor.ingest_batch(pings)
    grid = SpatialGrid()
    for d in drivers:
        grid.register(d["driver_id"], d["lat"], d["lon"], d["last_heartbeat"])
    reaped = grid.reap_ghosts(NOW)
    cell = cell_key(31.20, 121.45)
    surge = grid.surge_for_cell(cell, demand=40)
    dispatch = DispatchApi()
    requests = [(f"d{100 + i:03d}", "t0000") for i in range(16)]
    outcome = dispatch.parallel_accept(requests)
    fares = FareReconciler()
    for trip in trips:
        fares.register_trip(trip["trip_id"], trip["amount_cents"])
    for trip in trips:
        key = "fare-" + trip["trip_id"]
        fares.reconcile(trip["trip_id"], trip["amount_cents"], key)
        fares.reconcile(trip["trip_id"], trip["amount_cents"], key)
    return {
        "pings": len(pings),
        "accepted_pings": batch["accepted"],
        "dlq_count": batch["dlq_count"],
        "lag": batch["lag"],
        "drivers": len(drivers),
        "ghosts_reaped": len(reaped),
        "ghost_count": grid.ghost_count(NOW),
        "surge_example": surge,
        "deadlocks": outcome["deadlocks"],
        "double_assigned": outcome["double_assigned"],
        "dispatch_accepted": outcome["accepted"],
        "dispatch_conflicts": outcome["conflicts"],
        "trips": len(trips),
        "fare_drift_cents": fares.drift_cents(),
        "immutable_pct": fares.immutable_pct(),
        "journal_entries": len(fares.journal),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run_recovery(), indent=2, sort_keys=True))
