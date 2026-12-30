"""Postgres persistence through the pg8000 DBAPI driver.

When PGHOST is set every method opens a real TCP connection to
Postgres, runs parameterized SQL, commits, and closes cursor and
connection in a finally block. When PGHOST is unset the store reports
itself unconfigured and write methods return a skipped marker so
offline unit runs stay offline. There is no local stand in database.
"""

import pg8000.dbapi

from serialization import canonical_json, sanitize_for_json

TABLES = ("drivers", "gps_events", "gps_dlq", "trips",
          "fare_journal", "assignments")


class PgStore:
    """Durable records for drivers, pings, trips, and fare entries."""

    def __init__(self, settings):
        self.settings = settings

    @property
    def configured(self):
        return self.settings.pg_configured

    def _connect(self):
        return pg8000.dbapi.connect(
            user=self.settings.pg_user,
            host=self.settings.pg_host,
            database=self.settings.pg_database,
            port=self.settings.pg_port,
            password=self.settings.pg_secret or None,
            timeout=5,
        )

    def _run(self, work, write=True):
        """Run work(cursor) on a fresh connection, always closing it."""
        conn = self._connect()
        cursor = None
        try:
            cursor = conn.cursor()
            result = work(cursor)
            if write:
                conn.commit()
            return result
        finally:
            if cursor is not None:
                cursor.close()
            conn.close()

    def probe(self):
        """SELECT 1 against the real server, or an unconfigured note."""
        if not self.configured:
            return {"configured": False, "ok": False,
                    "detail": "PGHOST unset"}
        try:
            value = self._run(
                lambda cur: (cur.execute("SELECT 1"), cur.fetchone()[0])[1],
                write=False)
            return {"configured": True, "ok": value == 1,
                    "detail": "SELECT 1 returned 1"}
        except Exception as exc:
            return {"configured": True, "ok": False,
                    "detail": f"{type(exc).__name__}: {exc}"}

    def upsert_driver(self, driver_id, lat, lon, ts, cell):
        if not self.configured:
            return {"persisted": False, "reason": "unconfigured"}

        def work(cur):
            cur.execute(
                "INSERT INTO drivers (driver_id, lat, lon, last_heartbeat,"
                " cell_row, cell_col) VALUES (%s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (driver_id) DO UPDATE SET lat = EXCLUDED.lat,"
                " lon = EXCLUDED.lon,"
                " last_heartbeat = EXCLUDED.last_heartbeat,"
                " cell_row = EXCLUDED.cell_row,"
                " cell_col = EXCLUDED.cell_col",
                (str(driver_id), float(lat), float(lon), int(ts),
                 int(cell[0]), int(cell[1])))
            return {"persisted": True, "table": "drivers"}

        return self._run(work)

    def delete_driver(self, driver_id):
        if not self.configured:
            return {"persisted": False, "reason": "unconfigured"}

        def work(cur):
            cur.execute("DELETE FROM drivers WHERE driver_id = %s",
                        (str(driver_id),))
            return {"persisted": True, "deleted": cur.rowcount}

        return self._run(work)

    def record_gps_event(self, ping, ts):
        if not self.configured:
            return {"persisted": False, "reason": "unconfigured"}
        payload = canonical_json(sanitize_for_json(ping))

        def work(cur):
            cur.execute(
                "INSERT INTO gps_events (driver_id, lat, lon, ts, payload)"
                " VALUES (%s, %s, %s, %s, %s::jsonb) RETURNING id",
                (str(ping.get("driver_id")), float(ping["lat"]),
                 float(ping["lon"]), int(ping["ts"]), payload))
            return {"persisted": True, "id": cur.fetchone()[0]}

        return self._run(work)

    def record_dlq(self, ping, reason, ts):
        if not self.configured:
            return {"persisted": False, "reason": "unconfigured"}
        payload = canonical_json(sanitize_for_json(ping))
        driver_id = ping.get("driver_id") if isinstance(ping, dict) else None

        def work(cur):
            cur.execute(
                "INSERT INTO gps_dlq (driver_id, reason, payload,"
                " quarantined_at) VALUES (%s, %s, %s::jsonb, %s)"
                " RETURNING id",
                (str(driver_id) if driver_id is not None else None,
                 str(reason), payload, int(ts)))
            return {"persisted": True, "id": cur.fetchone()[0]}

        return self._run(work)

    def record_assignment(self, driver_id, trip_id, ts):
        if not self.configured:
            return {"persisted": False, "reason": "unconfigured"}

        def work(cur):
            cur.execute(
                "INSERT INTO assignments (trip_id, driver_id, assigned_at)"
                " VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (str(trip_id), str(driver_id), int(ts)))
            return {"persisted": True, "inserted": cur.rowcount}

        return self._run(work)

    def register_trip(self, trip_id, amount_cents, row_hash):
        if not self.configured:
            return {"persisted": False, "reason": "unconfigured"}

        def work(cur):
            cur.execute(
                "INSERT INTO trips (trip_id, amount_cents, row_hash)"
                " VALUES (%s, %s, %s) ON CONFLICT (trip_id) DO NOTHING",
                (str(trip_id), int(amount_cents), str(row_hash)))
            return {"persisted": True, "inserted": cur.rowcount}

        return self._run(work)

    def record_journal(self, entries):
        """Insert journal rows. The unique key absorbs client retries."""
        if not self.configured:
            return {"persisted": False, "reason": "unconfigured"}
        rows = list(entries)
        if not rows:
            return {"persisted": True, "inserted": 0}

        def work(cur):
            inserted = 0
            for entry in rows:
                cur.execute(
                    "INSERT INTO fare_journal (trip_id, kind, amount_cents,"
                    " idempotency_key) VALUES (%s, %s, %s, %s)"
                    " ON CONFLICT (idempotency_key) DO NOTHING",
                    (str(entry["trip_id"]), str(entry["kind"]),
                     int(entry["amount_cents"]), str(entry["key"])))
                inserted += cur.rowcount if cur.rowcount > 0 else 0
            return {"persisted": True, "inserted": inserted}

        return self._run(work)

    def counts(self):
        if not self.configured:
            return {"configured": False, "tables": {}}

        def work(cur):
            result = {}
            for table in TABLES:
                cur.execute(f"SELECT count(*) FROM {table}")
                result[table] = cur.fetchone()[0]
            return {"configured": True, "tables": result}

        return self._run(work, write=False)

    def table_names(self):
        if not self.configured:
            return []

        def work(cur):
            cur.execute(
                "SELECT table_name FROM information_schema.tables"
                " WHERE table_schema = 'public' ORDER BY table_name")
            return [row[0] for row in cur.fetchall()]

        return self._run(work, write=False)
