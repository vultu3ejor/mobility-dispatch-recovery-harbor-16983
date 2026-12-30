"""Application assembly and the seeded recovery run.

This module is the composition root. It builds the domain modules,
the Postgres store, the Redis cache, and the HTTP facing application
object, then routes requests through them. The HTTP server receives
this application by injection from main, so the serving path always
runs the same module set that a recovery run exercises.
"""

import random
import threading

import assignment_store
import cache_store
import config
import db_store
import dispatch_api
import event_log
import fare_math
import fare_reconciler
import geo_math
import gps_ingestor
import health
import http_api
import metrics
import retry_policy
import serialization
import spatial_grid
import timeutil
import validation
from cache_store import RedisCache
from config import describe_settings, load_scenario, settings_from_env
from db_store import PgStore
from dispatch_api import DispatchApi
from event_log import EventLog, summarize_events
from fare_math import quote_cents
from fare_reconciler import FareReconciler
from geo_math import eta_minutes, haversine_km
from gps_ingestor import GpsIngestor
from health import health_payload, health_status_code, probe_infra
from metrics import CounterRegistry, Distribution, Stopwatch, pct
from retry_policy import DEFAULT_POLICY, describe_policy
from serialization import canonical_json, digest_payload
from spatial_grid import SpatialGrid, cell_key
from timeutil import format_ts
from validation import ShapeError, as_int, as_number, as_text_id
from validation import clean_label, header_value, require_fields

NOW = 1700000000
MODULES = (
    assignment_store, cache_store, config, db_store, dispatch_api,
    event_log, fare_math, fare_reconciler, geo_math, gps_ingestor,
    health, http_api, metrics, retry_policy, serialization,
    spatial_grid, timeutil, validation,
)


def module_inventory():
    """Names of the business modules wired into this application."""
    return [module.__name__ for module in MODULES]


def build_outage(seed=416983, scenario=None):
    """Deterministic seeded outage: pings, drivers, and trips."""
    spec = dict(scenario) if scenario else load_scenario()
    now = int(spec.get("now", NOW))
    ping_count = int(spec.get("ping_count", 4000))
    driver_count = int(spec.get("driver_count", 180))
    ghost_count = int(spec.get("ghost_count", 60))
    trip_count = int(spec.get("trip_count", 600))
    base_lat = float(spec.get("base_lat", 31.20))
    base_lon = float(spec.get("base_lon", 121.45))
    span = float(spec.get("span_degrees", 0.10))
    rng = random.Random(seed)
    pings = []
    for i in range(ping_count):
        ping = {"driver_id": f"d{i % driver_count:03d}",
                "lat": base_lat + rng.random() * span,
                "lon": base_lon + rng.random() * span,
                "ts": now - rng.randint(0, 120)}
        if i % 20 == 0:
            ping["lat"] = float("nan")
        elif i % 20 == 1:
            ping["lat"] = 0.0
            ping["lon"] = 0.0
        elif i % 20 == 2:
            ping["lat"] = 91.5
        elif i % 20 == 3:
            ping["ts"] = now - 3600
        pings.append(ping)
    drivers = []
    for i in range(driver_count):
        ghost = i < ghost_count
        drivers.append({"driver_id": f"d{i:03d}",
                        "lat": base_lat + (i % 10) * 0.01,
                        "lon": base_lon + (i // 10) * 0.01,
                        "last_heartbeat": now - 400 if ghost else now - 10})
    trips = [{"trip_id": f"t{i:04d}",
              "amount_cents": 800 + (i * 37) % 4200}
             for i in range(trip_count)]
    return pings, drivers, trips


class Application:
    """Request routing over domain state plus durable stores."""

    def __init__(self, now=NOW, settings=None):
        self.now = now
        self.settings = settings or settings_from_env()
        self.ingestor = GpsIngestor(now=now)
        self.grid = SpatialGrid()
        self.dispatch = DispatchApi()
        self.fares = FareReconciler()
        self.db = PgStore(self.settings)
        self.cache = RedisCache(self.settings)
        self.events = EventLog()
        self.counters = CounterRegistry()
        self.latency = Distribution("handler_ms")
        self._lock = threading.Lock()

    def state_summary(self):
        return {
            "lag": self.ingestor.lag,
            "dlq_count": len(self.ingestor.dlq),
            "ghost_count": self.grid.ghost_count(self.now),
            "drivers": len(self.grid.drivers),
            "journal_entries": len(self.fares.journal),
        }

    def handle(self, method, path, body=None, headers=None):
        body = body or {}
        headers = headers or {}
        route = path.split("?", 1)[0]
        with Stopwatch(self.latency):
            try:
                code, payload = self._route(method, route, body, headers)
            except ShapeError as exc:
                code, payload = 400, exc.as_payload()
            except KeyError as exc:
                code, payload = 404, {"status": "not_found",
                                      "detail": str(exc)}
        self.counters.increment("http_request", method=method,
                                outcome=str(code))
        return code, payload

    def _route(self, method, path, body, headers):
        if method == "GET" and path == "/health":
            infra = probe_infra(self.settings, self.db, self.cache)
            payload = health_payload(self.state_summary(), infra)
            payload["settings"] = describe_settings(self.settings)
            payload["checked_at"] = format_ts(self.now)
            return health_status_code(infra), payload
        if method == "GET" and path == "/api/v1/metrics":
            return 200, self.metrics_payload()
        if method == "POST" and path == "/api/v1/gps/ingest":
            return self._ingest(body)
        if method == "POST" and path == "/api/v1/drivers/heartbeat":
            return self._heartbeat(body)
        if method == "POST" and path == "/api/v1/grid/reap":
            return self._reap(body)
        if method == "POST" and path == "/api/v1/trips/accept":
            return self._accept(body)
        if method == "POST" and path == "/api/v1/fares/reconcile":
            return self._reconcile(body, headers)
        if method == "POST" and path == "/api/v1/fares/quote":
            return self._quote(body)
        return 404, {"status": "not_found", "path": path}

    def _ingest(self, body):
        result = dict(self.ingestor.ingest(body))
        self.events.append("gps_ingest", {"result": result}, ts=self.now)
        if result["status"] == "accepted":
            stored = self.db.record_gps_event(body, self.now)
            if isinstance(body, dict) and body.get("driver_id"):
                self.cache.remember_gps(body["driver_id"],
                                        body.get("ts", self.now))
        else:
            stored = self.db.record_dlq(body, result.get("reason"),
                                        self.now)
        result["persisted"] = stored.get("persisted", False)
        return result["code"], result

    def _heartbeat(self, body):
        require_fields(body, ("driver_id", "lat", "lon", "ts"))
        driver_id = as_text_id(body, "driver_id")
        lat = as_number(body, "lat")
        lon = as_number(body, "lon")
        ts = as_int(body, "ts")
        cell = self.grid.register(driver_id, lat, lon, ts)
        stored = self.db.upsert_driver(driver_id, lat, lon, ts, cell)
        cached = self.cache.remember_driver(driver_id, cell, ts)
        self.events.append("heartbeat", {"driver_id": driver_id},
                           ts=self.now)
        return 200, {"status": "registered", "driver_id": driver_id,
                     "cell": list(cell),
                     "persisted": stored.get("persisted", False),
                     "cached": cached.get("cached", False)}

    def _reap(self, body):
        now = int(body.get("now", self.now))
        cells = {driver_id: record["cell"]
                 for driver_id, record in self.grid.drivers.items()}
        reaped = self.grid.reap_ghosts(now)
        for driver_id in reaped:
            self.db.delete_driver(driver_id)
            self.cache.forget_driver(driver_id, cells.get(driver_id))
        self.events.append("grid_reap", {"reaped": reaped}, ts=now)
        return 200, {"reaped": reaped,
                     "ghost_count": self.grid.ghost_count(now)}

    def _accept(self, body):
        require_fields(body, ("driver_id", "trip_id"))
        driver_id = as_text_id(body, "driver_id")
        trip_id = as_text_id(body, "trip_id")
        result = dict(self.dispatch.accept(driver_id, trip_id))
        if result["status"] == "accepted":
            stored = self.db.record_assignment(driver_id, trip_id, self.now)
            self.cache.remember_assignment(driver_id, trip_id)
            result["persisted"] = stored.get("persisted", False)
        self.events.append("trip_accept", {"result": result}, ts=self.now)
        return result["code"], result

    def _reconcile(self, body, headers):
        require_fields(body, ("trip_id", "amount_cents"))
        trip_id = as_text_id(body, "trip_id")
        amount = as_int(body, "amount_cents")
        key = (header_value(headers, "Idempotency-Key")
               or body.get("idempotency_key"))
        if not key:
            return 400, {"status": "missing_idempotency_key"}
        if trip_id not in self.fares.trips:
            row_hash = self.fares.register_trip(trip_id, amount)
            self.db.register_trip(trip_id, amount, row_hash)
        before = len(self.fares.journal)
        result = dict(self.fares.reconcile(trip_id, amount, str(key)))
        new_entries = self.fares.journal[before:]
        if new_entries:
            self.db.record_journal(new_entries)
            self.cache.remember_fare_key(str(key), trip_id)
        result["drift_cents"] = self.fares.drift_cents()
        self.events.append("fare_reconcile", {"trip_id": trip_id},
                           ts=self.now)
        return result["code"], result

    def _quote(self, body):
        require_fields(body, ("lat", "lon", "dest_lat", "dest_lon"))
        lat = as_number(body, "lat")
        lon = as_number(body, "lon")
        dest_lat = as_number(body, "dest_lat")
        dest_lon = as_number(body, "dest_lon")
        demand = int(body.get("demand", 0))
        cell = cell_key(lat, lon)
        surge = self.grid.surge_for_cell(cell, demand)
        distance = haversine_km(lat, lon, dest_lat, dest_lon)
        quote = quote_cents(distance, eta_minutes(distance), surge)
        quote["cell"] = list(cell)
        quote["distance_km"] = round(distance, 4)
        quote["label"] = clean_label(body.get("label", "quote"))
        return 200, quote

    def metrics_payload(self):
        infra = probe_infra(self.settings, self.db, self.cache)
        return {
            "state": self.state_summary(),
            "counters": self.counters.snapshot(),
            "latency": self.latency.summary(),
            "events": summarize_events(self.events),
            "ingestor": self.ingestor.snapshot(),
            "grid": self.grid.snapshot(self.now),
            "dispatch": self.dispatch.snapshot(),
            "fares": self.fares.snapshot(),
            "infra": infra,
            "db_counts": self.db.counts(),
            "modules": module_inventory(),
        }


def build_application(now=NOW, settings=None):
    """Construct the application object the HTTP layer serves."""
    return Application(now=now, settings=settings)


def run_recovery(seed=416983):
    """Run the seeded outage end to end and report measured metrics."""
    settings = settings_from_env()
    scenario = settings.scenario
    now = int(scenario.get("now", NOW))
    pings, drivers, trips = build_outage(seed, scenario)
    app = build_application(now=now, settings=settings)
    ingestor = app.ingestor
    batch = ingestor.ingest_batch(pings)
    grid = app.grid
    for driver in drivers:
        grid.register(driver["driver_id"], driver["lat"], driver["lon"],
                      driver["last_heartbeat"])
    reaped = grid.reap_ghosts(now)
    cell = cell_key(float(scenario.get("base_lat", 31.20)),
                    float(scenario.get("base_lon", 121.45)))
    surge = grid.surge_for_cell(
        cell, demand=int(scenario.get("demand_example", 40)))
    dispatch = app.dispatch
    parallel = int(scenario.get("parallel_requests", 16))
    requests = [(f"d{100 + i:03d}", "t0000") for i in range(parallel)]
    outcome = dispatch.parallel_accept(requests)
    fares = app.fares
    for trip in trips:
        fares.register_trip(trip["trip_id"], trip["amount_cents"])
    for trip in trips:
        key = "fare-" + trip["trip_id"]
        fares.reconcile(trip["trip_id"], trip["amount_cents"], key)
        fares.reconcile(trip["trip_id"], trip["amount_cents"], key)
    _exercise_support_modules(app, cell, batch, reaped)
    return {
        "pings": len(pings),
        "accepted_pings": batch["accepted"],
        "dlq_count": batch["dlq_count"],
        "lag": batch["lag"],
        "drivers": len(drivers),
        "ghosts_reaped": len(reaped),
        "ghost_count": grid.ghost_count(now),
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


def _exercise_support_modules(app, cell, batch, reaped):
    """Touch every wired module once so a recovery run covers the tree."""
    infra = probe_infra(app.settings, app.db, app.cache)
    app.cache.remember_summary("lag", batch["lag"])
    app.cache.lookup("recovery:lag")
    app.events.append("recovery_run",
                      {"reaped": len(reaped), "infra_ok": infra["ok"]},
                      ts=app.now)
    digest_payload({"batch": batch, "cell": list(cell)})
    canonical_json(app.state_summary())
    describe_policy(DEFAULT_POLICY)
    describe_settings(app.settings)
    app.grid.cell_snapshot(cell, demand=40)
    app.grid.nearest_driver(31.23, 121.47)
    app.ingestor.arrival_buckets()
    app.dispatch.attempt_history("t0000")
    app.fares.snapshot()
    pct(batch["accepted"], max(1, batch["accepted"] + batch["dlq_count"]))
    adapter = http_api.DispatchHttpApi(now=app.now, app=app)
    adapter.handle("GET", "/health")
    adapter.handle("POST", "/api/v1/fares/quote",
                   {"lat": 31.23, "lon": 121.47,
                    "dest_lat": 31.30, "dest_lon": 121.55, "demand": 10})
    return infra


if __name__ == "__main__":
    print(canonical_json(run_recovery()))
