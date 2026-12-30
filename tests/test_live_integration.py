"""Live integration checks against real Postgres, Redis, and HTTP.

These tests run when REQUIRE_LIVE_INFRA=1 or PGHOST is set, which is
the case inside the compose verify service. They talk to Postgres
with pg8000, to Redis with redis-py, and to the api service with
urllib, independently of the application stores, then cross check
that HTTP actions landed as database rows and cache keys.
"""

import json
import math
import os
import unittest
import urllib.error
import urllib.request
import uuid

NOW = 1700000000
LIVE = os.environ.get("REQUIRE_LIVE_INFRA") == "1" or bool(
    os.environ.get("PGHOST"))
API_BASE = os.environ.get("API_BASE_URL", "http://api:8080").rstrip("/")


def suffix():
    return uuid.uuid4().hex[:12]


def http_json(method, path, body=None, headers=None):
    data = None
    request_headers = {"Content-Type": "application/json"}
    if headers:
        request_headers.update(headers)
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        API_BASE + path, data=data, headers=request_headers,
        method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(
                response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw else {}


def pg_connect():
    import pg8000.dbapi
    return pg8000.dbapi.connect(
        user=os.environ.get("PGUSER", "dispatch"),
        host=os.environ["PGHOST"],
        database=os.environ.get("PGDATABASE", "dispatch"),
        port=int(os.environ.get("PGPORT", "5432")),
        password=os.environ.get("PGPASSWORD") or None,
        timeout=5,
    )


def pg_query(sql, params=()):
    conn = pg_connect()
    cursor = None
    try:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        # pg8000 fetchall returns a tuple of tuples. Normalize to a
        # list of tuples so assertions compare one stable shape.
        return [tuple(row) for row in cursor.fetchall()]
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()


def redis_client():
    import redis
    return redis.Redis(
        host=os.environ["REDIS_HOST"],
        port=int(os.environ.get("REDIS_PORT", "6379")),
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )


@unittest.skipUnless(LIVE, "live infra not configured")
class TestLiveIntegration(unittest.TestCase):
    def test_health_reports_live_dependencies(self):
        code, body = http_json("GET", "/health")
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["postgres"]["configured"])
        self.assertTrue(body["postgres"]["ok"])
        self.assertTrue(body["redis"]["configured"])
        self.assertTrue(body["redis"]["ok"])

    def test_postgres_schema_present(self):
        rows = pg_query(
            "SELECT table_name FROM information_schema.tables"
            " WHERE table_schema = 'public'")
        tables = {row[0] for row in rows}
        for expected in ("drivers", "gps_events", "gps_dlq", "trips",
                         "fare_journal", "assignments"):
            self.assertIn(expected, tables)
        self.assertEqual(pg_query("SELECT 1")[0][0], 1)

    def test_gps_poison_lands_in_dlq_and_valid_in_events(self):
        tag = suffix()
        poison_driver = f"live-poison-{tag}"
        code, body = http_json(
            "POST", "/api/v1/gps/ingest",
            {"driver_id": poison_driver, "lat": float("nan"),
             "lon": 121.47, "ts": NOW - 5})
        self.assertEqual(code, 422)
        self.assertEqual(body["reason"], "nan_coordinate")
        rows = pg_query(
            "SELECT reason FROM gps_dlq WHERE driver_id = %s",
            (poison_driver,))
        self.assertEqual([row[0] for row in rows], ["nan_coordinate"])

        valid_driver = f"live-valid-{tag}"
        code, body = http_json(
            "POST", "/api/v1/gps/ingest",
            {"driver_id": valid_driver, "lat": 31.23, "lon": 121.47,
             "ts": NOW - 5})
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "accepted")
        rows = pg_query(
            "SELECT count(*) FROM gps_events WHERE driver_id = %s",
            (valid_driver,))
        self.assertEqual(rows[0][0], 1)

    def test_heartbeat_writes_driver_row_and_redis_presence(self):
        tag = suffix()
        driver_id = f"live-driver-{tag}"
        client = redis_client()
        try:
            before = client.info("stats")["total_commands_processed"]
            code, body = http_json(
                "POST", "/api/v1/drivers/heartbeat",
                {"driver_id": driver_id, "lat": 31.23, "lon": 121.47,
                 "ts": NOW - 5})
            self.assertEqual(code, 200)
            self.assertTrue(body["persisted"])
            key = f"driver:{driver_id}:presence"
            self.assertIsNotNone(client.get(key))
            ttl = client.ttl(key)
            self.assertGreater(ttl, 0)
            self.assertLessEqual(ttl, 120)
            cell = (math.floor(31.23 / 0.01), math.floor(121.47 / 0.01))
            members = client.smembers(
                f"cell:{cell[0]}:{cell[1]}:drivers")
            self.assertIn(driver_id, members)
            after = client.info("stats")["total_commands_processed"]
            self.assertGreater(after, before)
        finally:
            client.close()
        rows = pg_query(
            "SELECT cell_row, cell_col FROM drivers WHERE driver_id = %s",
            (driver_id,))
        self.assertEqual(len(rows), 1)

    def test_accept_conflict_and_assignment_row(self):
        tag = suffix()
        trip_id = f"live-trip-{tag}"
        first_driver = f"live-a-{tag}"
        second_driver = f"live-b-{tag}"
        code, body = http_json(
            "POST", "/api/v1/trips/accept",
            {"driver_id": first_driver, "trip_id": trip_id})
        self.assertEqual(code, 200)
        code, body = http_json(
            "POST", "/api/v1/trips/accept",
            {"driver_id": second_driver, "trip_id": trip_id})
        self.assertEqual(code, 409)
        self.assertEqual(body["status"], "conflict")
        rows = pg_query(
            "SELECT driver_id FROM assignments WHERE trip_id = %s",
            (trip_id,))
        self.assertEqual([row[0] for row in rows], [first_driver])
        client = redis_client()
        try:
            self.assertEqual(client.get(f"trip:{trip_id}:driver"),
                             first_driver)
        finally:
            client.close()

    def test_fare_reconcile_idempotent_journal_and_cache(self):
        tag = suffix()
        trip_id = f"live-fare-{tag}"
        key = f"live-key-{tag}"
        payload = {"trip_id": trip_id, "amount_cents": 1800}
        code, body = http_json("POST", "/api/v1/fares/reconcile",
                               payload, {"Idempotency-Key": key})
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "posted")
        code, body = http_json("POST", "/api/v1/fares/reconcile",
                               payload, {"Idempotency-Key": key})
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "duplicate")
        rows = pg_query(
            "SELECT kind, amount_cents FROM fare_journal"
            " WHERE idempotency_key = %s", (key,))
        self.assertEqual(rows, [("charge", 1800)])
        rows = pg_query(
            "SELECT amount_cents FROM trips WHERE trip_id = %s",
            (trip_id,))
        self.assertEqual(rows, [(1800,)])
        client = redis_client()
        try:
            self.assertEqual(client.get(f"fare:key:{key}"), trip_id)
            self.assertGreater(client.ttl(f"fare:key:{key}"), 0)
        finally:
            client.close()

    def test_reap_ghost_clears_row_and_presence(self):
        tag = suffix()
        ghost_id = f"live-ghost-{tag}"
        fresh_id = f"live-fresh-{tag}"
        for driver_id, ts in ((ghost_id, NOW - 400), (fresh_id, NOW - 5)):
            code, _ = http_json(
                "POST", "/api/v1/drivers/heartbeat",
                {"driver_id": driver_id, "lat": 31.24, "lon": 121.48,
                 "ts": ts})
            self.assertEqual(code, 200)
        code, body = http_json("POST", "/api/v1/grid/reap", {"now": NOW})
        self.assertEqual(code, 200)
        self.assertIn(ghost_id, body["reaped"])
        self.assertNotIn(fresh_id, body["reaped"])
        rows = pg_query(
            "SELECT driver_id FROM drivers WHERE driver_id = %s",
            (ghost_id,))
        self.assertEqual(rows, [])
        client = redis_client()
        try:
            self.assertIsNone(client.get(f"driver:{ghost_id}:presence"))
            self.assertIsNotNone(client.get(f"driver:{fresh_id}:presence"))
        finally:
            client.close()


if __name__ == "__main__":
    unittest.main()
