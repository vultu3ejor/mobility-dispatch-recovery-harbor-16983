import math
import os
import pathlib
import sys
import unittest

APP_DIR = os.environ.get("HARBOR_APP_DIR") or str(
    pathlib.Path(__file__).resolve().parent.parent / "environment" / "app")
sys.path.insert(0, APP_DIR)

from dispatch_api import DispatchApi, canonical_lock_order
from fare_reconciler import FareReconciler, ImmutableTripError
from gps_ingestor import GpsIngestor
from service import run_recovery
from spatial_grid import SpatialGrid, cell_key, surge_multiplier

NOW = 1700000000


def ping(lat=31.23, lon=121.47, ts=NOW - 5, driver="d001"):
    return {"driver_id": driver, "lat": lat, "lon": lon, "ts": ts}


class TestGps(unittest.TestCase):
    def setUp(self):
        self.ing = GpsIngestor(now=NOW)

    def test_valid_ping_accepted_lag_zero(self):
        result = self.ing.ingest(ping())
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["code"], 200)
        self.assertEqual(self.ing.lag, 0)

    def test_nan_quarantined(self):
        result = self.ing.ingest(ping(lat=float("nan")))
        self.assertEqual(result["status"], "quarantined")
        self.assertEqual(result["code"], 422)
        self.assertEqual(result["reason"], "nan_coordinate")
        self.assertEqual(len(self.ing.dlq), 1)
        self.assertEqual(self.ing.dlq[0]["reason"], "nan_coordinate")

    def test_inf_quarantined(self):
        result = self.ing.ingest(ping(lon=float("inf")))
        self.assertEqual(result["reason"], "nan_coordinate")
        self.assertEqual(result["code"], 422)

    def test_null_island_quarantined(self):
        result = self.ing.ingest(ping(lat=0.0, lon=0.0))
        self.assertEqual(result["reason"], "null_island")
        self.assertEqual(result["code"], 422)

    def test_out_of_range_lat(self):
        self.assertEqual(self.ing.ingest(ping(lat=91.5))["reason"],
                         "out_of_range")
        self.assertEqual(self.ing.ingest(ping(lat=-90.5))["reason"],
                         "out_of_range")

    def test_out_of_range_lon(self):
        self.assertEqual(self.ing.ingest(ping(lon=181.0))["reason"],
                         "out_of_range")
        self.assertEqual(self.ing.ingest(ping(lon=-180.5))["reason"],
                         "out_of_range")

    def test_boundary_coordinates_accepted(self):
        self.assertEqual(self.ing.ingest(ping(lat=90.0, lon=180.0))["status"],
                         "accepted")
        self.assertEqual(self.ing.ingest(ping(lat=-90.0, lon=-180.0))["status"],
                         "accepted")

    def test_stale_timestamp_quarantined(self):
        result = self.ing.ingest(ping(ts=NOW - 3600))
        self.assertEqual(result["reason"], "stale_timestamp")

    def test_future_timestamp_quarantined(self):
        result = self.ing.ingest(ping(ts=NOW + 3600))
        self.assertEqual(result["reason"], "stale_timestamp")

    def test_missing_and_malformed(self):
        self.assertEqual(self.ing.ingest({"lat": 31.0})["reason"],
                         "missing_field")
        self.assertEqual(self.ing.ingest("not-a-ping")["reason"],
                         "malformed_ping")
        self.assertEqual(self.ing.ingest(ping(lat="north"))["reason"],
                         "malformed_ping")

    def test_batch_drains_to_zero_lag(self):
        batch = [ping(driver=f"d{i:03d}") for i in range(50)]
        batch += [ping(lat=float("nan")), ping(lat=0.0, lon=0.0),
                  ping(lat=91.5), ping(ts=NOW - 3600)]
        summary = self.ing.ingest_batch(batch)
        self.assertEqual(summary["accepted"], 50)
        self.assertEqual(summary["quarantined"], 4)
        self.assertEqual(summary["lag"], 0)
        self.assertEqual(summary["dlq_count"], 4)
        reasons = [e["reason"] for e in self.ing.dlq]
        self.assertEqual(reasons, ["nan_coordinate", "null_island",
                                   "out_of_range", "stale_timestamp"])


class TestGrid(unittest.TestCase):
    def setUp(self):
        self.grid = SpatialGrid()

    def test_cell_key_floor(self):
        self.assertEqual(cell_key(31.234, 121.478), (3123, 12147))
        self.assertEqual(cell_key(31.230, 121.470), (3123, 12147))
        self.assertEqual(cell_key(-0.001, -0.001), (-1, -1))

    def test_ghost_ttl_boundary(self):
        self.grid.register("fresh89", 31.23, 121.47, NOW - 89)
        self.grid.register("edge90", 31.23, 121.47, NOW - 90)
        self.grid.register("ghost91", 31.23, 121.47, NOW - 91)
        reaped = self.grid.reap_ghosts(NOW)
        self.assertEqual(reaped, ["ghost91"])
        self.assertIn("fresh89", self.grid.drivers)
        self.assertIn("edge90", self.grid.drivers)
        self.assertEqual(self.grid.ghost_count(NOW), 0)

    def test_heartbeat_revives_driver(self):
        self.grid.register("d1", 31.23, 121.47, NOW - 500)
        self.grid.heartbeat("d1", NOW - 5)
        self.assertEqual(self.grid.reap_ghosts(NOW), [])
        self.assertIn("d1", self.grid.drivers)

    def test_surge_exact_values(self):
        self.assertEqual(surge_multiplier(10, 0), 1.0)
        self.assertEqual(surge_multiplier(10, 10), 1.0)
        self.assertEqual(surge_multiplier(10, 11), 1.25)
        self.assertEqual(surge_multiplier(10, 20), 1.25)
        self.assertEqual(surge_multiplier(10, 21), 1.5)
        self.assertEqual(surge_multiplier(10, 30), 1.5)
        self.assertEqual(surge_multiplier(10, 31), 2.0)
        self.assertEqual(surge_multiplier(10, 50), 2.0)
        self.assertEqual(surge_multiplier(10, 51), 3.0)
        self.assertEqual(surge_multiplier(0, 5), 3.0)

    def test_surge_restored_after_reap(self):
        for i in range(10):
            self.grid.register(f"live{i}", 31.23, 121.47, NOW - 5)
        for i in range(40):
            self.grid.register(f"ghost{i}", 31.23, 121.47, NOW - 400)
        cell = cell_key(31.23, 121.47)
        self.assertEqual(self.grid.supply_in_cell(cell), 50)
        reaped = self.grid.reap_ghosts(NOW)
        self.assertEqual(len(reaped), 40)
        self.assertEqual(self.grid.supply_in_cell(cell), 10)
        self.assertEqual(self.grid.surge_for_cell(cell, demand=25), 1.5)


class TestDispatch(unittest.TestCase):
    def test_canonical_lock_order(self):
        self.assertEqual(canonical_lock_order("d9", "t1"),
                         ("driver:d9", "trip:t1"))
        self.assertEqual(canonical_lock_order("d1", "t9"),
                         ("driver:d1", "trip:t9"))

    def test_accept_then_conflict_same_trip(self):
        api = DispatchApi()
        first = api.accept("d1", "t1")
        second = api.accept("d2", "t1")
        self.assertEqual(first["code"], 200)
        self.assertEqual(second["status"], "conflict")
        self.assertEqual(second["code"], 409)
        self.assertEqual(api.assigned, {"t1": "d1"})

    def test_conflict_same_driver(self):
        api = DispatchApi()
        api.accept("d1", "t1")
        again = api.accept("d1", "t2")
        self.assertEqual(again["code"], 409)
        self.assertNotIn("t2", api.assigned)

    def test_lock_order_recorded(self):
        api = DispatchApi()
        api.accept("d7", "t3")
        self.assertEqual(api.last_lock_order, ("driver:d7", "trip:t3"))

    def test_parallel_16_no_deadlock_no_double(self):
        api = DispatchApi()
        requests = [(f"d{i:02d}", "t-hot") for i in range(16)]
        outcome = api.parallel_accept(requests)
        self.assertEqual(outcome["accepted"], 1)
        self.assertEqual(outcome["conflicts"], 15)
        self.assertEqual(outcome["deadlocks"], 0)
        self.assertEqual(outcome["double_assigned"], 0)
        codes = sorted(r["code"] for r in outcome["results"])
        self.assertEqual(codes, [200] + [409] * 15)

    def test_parallel_distinct_pairs_all_accepted(self):
        api = DispatchApi()
        requests = [(f"d{i:02d}", f"t{i:02d}") for i in range(16)]
        outcome = api.parallel_accept(requests)
        self.assertEqual(outcome["accepted"], 16)
        self.assertEqual(outcome["double_assigned"], 0)
        self.assertEqual(outcome["deadlocks"], 0)


class TestFare(unittest.TestCase):
    def setUp(self):
        self.fares = FareReconciler()
        self.fares.register_trip("t1", 1500)

    def test_idempotent_retry_posts_once(self):
        first = self.fares.reconcile("t1", 1500, "key-1")
        retry = self.fares.reconcile("t1", 1500, "key-1")
        self.assertEqual(first["status"], "posted")
        self.assertEqual(retry["status"], "duplicate")
        self.assertEqual(retry["posted_cents"], 0)
        self.assertEqual(len(self.fares.journal), 1)
        self.assertEqual(self.fares.drift_cents(), 0)

    def test_compensating_entry_fixes_wrong_amount(self):
        result = self.fares.reconcile("t1", 1200, "key-2")
        self.assertEqual(result["posted_cents"], 1500)
        kinds = [e["kind"] for e in self.fares.journal]
        self.assertEqual(kinds, ["charge", "compensation"])
        self.assertEqual(self.fares.journal[1]["amount_cents"], 300)
        self.assertEqual(self.fares.drift_cents(), 0)

    def test_overcharge_compensated_down(self):
        self.fares.reconcile("t1", 2000, "key-3")
        self.assertEqual(self.fares.journal[1]["amount_cents"], -500)
        self.assertEqual(self.fares.drift_cents(), 0)

    def test_trip_mutation_rejected(self):
        before = self.fares.trip_hash("t1")
        with self.assertRaises(ImmutableTripError):
            self.fares.mutate_trip("t1", 1)
        self.assertEqual(self.fares.trip_hash("t1"), before)
        self.assertEqual(self.fares.trips["t1"]["amount_cents"], 1500)

    def test_trip_deletion_rejected(self):
        with self.assertRaises(ImmutableTripError):
            self.fares.delete_trip("t1")
        self.assertIn("t1", self.fares.trips)

    def test_reregister_rejected(self):
        with self.assertRaises(ImmutableTripError):
            self.fares.register_trip("t1", 999)

    def test_drift_before_reconcile_is_negative(self):
        self.assertEqual(self.fares.drift_cents(), -1500)

    def test_immutable_pct_full(self):
        for i in range(20):
            self.fares.register_trip(f"tx{i}", 1000 + i)
        self.assertEqual(self.fares.immutable_pct(), 100.0)


class TestService(unittest.TestCase):
    def test_seeded_recovery_metrics(self):
        m = run_recovery(seed=416983)
        self.assertEqual(m["pings"], 4000)
        self.assertEqual(m["accepted_pings"] + m["dlq_count"], 4000)
        self.assertEqual(m["dlq_count"], 800)
        self.assertEqual(m["accepted_pings"], 3200)
        self.assertEqual(m["lag"], 0)
        self.assertEqual(m["drivers"], 180)
        self.assertEqual(m["ghosts_reaped"], 60)
        self.assertEqual(m["ghost_count"], 0)
        self.assertEqual(m["deadlocks"], 0)
        self.assertEqual(m["double_assigned"], 0)
        self.assertEqual(m["dispatch_accepted"], 1)
        self.assertEqual(m["dispatch_conflicts"], 15)
        self.assertEqual(m["trips"], 600)
        self.assertEqual(m["fare_drift_cents"], 0)
        self.assertEqual(m["immutable_pct"], 100.0)
        self.assertEqual(m["journal_entries"], 600)

    def test_recovery_is_deterministic(self):
        self.assertEqual(run_recovery(), run_recovery())



class TestHttpApi(unittest.TestCase):
    def setUp(self):
        from http_api import DispatchHttpApi
        self.api = DispatchHttpApi(now=NOW)

    def test_health(self):
        code, body = self.api.handle("GET", "/health")
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")

    def test_gps_ingest_poison_returns_422(self):
        code, body = self.api.handle(
            "POST", "/api/v1/gps/ingest",
            {"driver_id": "d1", "lat": float("nan"), "lon": 121.47,
             "ts": NOW - 5})
        self.assertEqual(code, 422)
        self.assertEqual(body["reason"], "nan_coordinate")
        code, body = self.api.handle(
            "POST", "/api/v1/gps/ingest", ping())
        self.assertEqual(code, 200)

    def test_accept_conflict_returns_409(self):
        code, _ = self.api.handle("POST", "/api/v1/trips/accept",
                                  {"driver_id": "d1", "trip_id": "t1"})
        self.assertEqual(code, 200)
        code, body = self.api.handle("POST", "/api/v1/trips/accept",
                                     {"driver_id": "d2", "trip_id": "t1"})
        self.assertEqual(code, 409)
        self.assertEqual(body["status"], "conflict")

    def test_fare_reconcile_idempotency_header(self):
        payload = {"trip_id": "t9", "amount_cents": 1800}
        code, body = self.api.handle("POST", "/api/v1/fares/reconcile",
                                     payload, {"Idempotency-Key": "k9"})
        self.assertEqual(code, 200)
        self.assertEqual(body["drift_cents"], 0)
        code, body = self.api.handle("POST", "/api/v1/fares/reconcile",
                                     payload, {"Idempotency-Key": "k9"})
        self.assertEqual(body["status"], "duplicate")
        self.assertEqual(body["drift_cents"], 0)
        code, _ = self.api.handle("POST", "/api/v1/fares/reconcile",
                                  payload, {})
        self.assertEqual(code, 400)

    def test_unknown_route_404(self):
        code, _ = self.api.handle("GET", "/nope")
        self.assertEqual(code, 404)


class TestNegative(unittest.TestCase):
    def test_poison_batch_never_crashes(self):
        ing = GpsIngestor(now=NOW)
        batch = [None, 42, {}, {"lat": float("nan"), "lon": 0.0, "ts": NOW},
                 ping(lat=1e9), ping(ts=-5)]
        summary = ing.ingest_batch(batch)
        self.assertEqual(summary["accepted"], 0)
        self.assertEqual(summary["quarantined"], 6)
        self.assertEqual(summary["lag"], 0)

    def test_unknown_trip_reconcile_raises(self):
        fares = FareReconciler()
        with self.assertRaises(KeyError):
            fares.reconcile("nope", 100, "key-x")


class TestSupportModules(unittest.TestCase):
    def test_geo_and_fare_math(self):
        from fare_math import format_cents, parse_cents, quote_cents
        from fare_math import split_cents
        from geo_math import bearing_deg, cell_neighbors, haversine_km
        self.assertAlmostEqual(haversine_km(31.23, 121.47, 31.23, 121.47),
                               0.0, places=9)
        self.assertGreater(haversine_km(31.23, 121.47, 31.30, 121.55), 5.0)
        self.assertTrue(0.0 <= bearing_deg(31.23, 121.47, 31.30, 121.55)
                        < 360.0)
        self.assertEqual(len(cell_neighbors((3123, 12147))), 8)
        quote = quote_cents(10.0, 20.0, surge=1.5)
        self.assertEqual(quote["subtotal_cents"], 3290)
        self.assertEqual(quote["total_cents"], 5025)
        self.assertEqual(sum(split_cents(1000, 3)), 1000)
        self.assertEqual(parse_cents(format_cents(12345)), 12345)
        self.assertEqual(format_cents(-250), "-2.50")

    def test_serialization_and_event_log(self):
        from event_log import EventLog
        from serialization import canonical_json, digest_payload
        from serialization import sanitize_for_json
        cleaned = sanitize_for_json({"lat": float("nan"),
                                     "lon": float("inf")})
        self.assertEqual(cleaned, {"lat": "NaN", "lon": "Infinity"})
        self.assertEqual(canonical_json({"b": 1, "a": 2}),
                         '{"a":2,"b":1}')
        self.assertEqual(len(digest_payload({"a": 1})), 64)
        log = EventLog()
        log.append("one", {"n": 1}, ts=NOW)
        log.append("two", {"n": 2}, ts=NOW)
        self.assertTrue(log.verify_chain())
        self.assertEqual(log.counts_by_kind(), {"one": 1, "two": 1})

    def test_config_metrics_retry_validation(self):
        from config import settings_from_env
        from metrics import CounterRegistry, Distribution
        from retry_policy import BackoffPolicy, classify_error
        from validation import ShapeError, header_value, require_fields
        settings = settings_from_env({"PGHOST": "db", "REDIS_HOST": "cache",
                                      "REQUIRE_LIVE_INFRA": "1"})
        self.assertTrue(settings.pg_configured)
        self.assertTrue(settings.redis_configured)
        self.assertTrue(settings.require_live_infra)
        offline = settings_from_env({})
        self.assertFalse(offline.pg_configured)
        counters = CounterRegistry()
        counters.increment("hits", route="/health")
        counters.increment("hits", route="/health")
        self.assertEqual(counters.total_for("hits"), 2)
        dist = Distribution("ms")
        for value in (10, 20, 30, 40):
            dist.observe(value)
        self.assertEqual(dist.summary()["count"], 4)
        policy = BackoffPolicy()
        self.assertEqual(policy.schedule_ms(), [100, 200, 400, 800])
        self.assertEqual(classify_error(TimeoutError("timed out")),
                         "connect_timeout")
        self.assertEqual(header_value({"Idempotency-Key": "k"},
                                      "idempotency-key"), "k")
        with self.assertRaises(ShapeError):
            require_fields({}, ("driver_id",))

    def test_unconfigured_stores_report_plainly(self):
        from cache_store import RedisCache
        from config import settings_from_env
        from db_store import PgStore
        settings = settings_from_env({})
        self.assertFalse(PgStore(settings).probe()["configured"])
        cache = RedisCache(settings)
        self.assertFalse(cache.probe()["configured"])
        cache.remember_driver("d1", (3123, 12147), NOW)
        self.assertEqual(cache.cell_members((3123, 12147)), ["d1"])
        self.assertGreater(cache.ttl("driver:d1:presence"), 0)
        cache.forget_driver("d1", (3123, 12147))
        self.assertEqual(cache.cell_members((3123, 12147)), [])

    def test_http_quote_metrics_and_health_shape(self):
        from http_api import DispatchHttpApi
        api = DispatchHttpApi(now=NOW)
        code, body = api.handle("GET", "/health")
        self.assertEqual(code, 200)
        self.assertIn("postgres", body)
        self.assertIn("redis", body)
        code, quote = api.handle(
            "POST", "/api/v1/fares/quote",
            {"lat": 31.23, "lon": 121.47, "dest_lat": 31.30,
             "dest_lon": 121.55, "demand": 5})
        self.assertEqual(code, 200)
        self.assertGreater(quote["total_cents"], 0)
        self.assertGreater(quote["distance_km"], 0)
        code, metrics_body = api.handle("GET", "/api/v1/metrics")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(metrics_body["modules"]), 14)
        code, body = api.handle("POST", "/api/v1/trips/accept", {})
        self.assertEqual(code, 400)

    def test_module_inventory_covers_tree(self):
        import pathlib as _pathlib
        from service import module_inventory
        stems = {p.stem for p in _pathlib.Path(APP_DIR).glob("*.py")}
        inventory = set(module_inventory()) | {"main", "service"}
        self.assertEqual(stems - inventory, set())
        self.assertGreaterEqual(len(stems), 14)


if __name__ == "__main__":
    unittest.main()
