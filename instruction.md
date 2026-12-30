# Mobility dispatch recovery

Version: 3.0.0. Category: B4. Main language: Python.

Scope boundary: fix the coupled recovery behavior in environment/app
so the seeded outage recovers to lag 0, zero ghosts, zero deadlocks,
zero double assignments, zero fare drift in cents and 100 percent
immutable trip rows. Dependency footprint: Python 3.12 plus two
pinned drivers in requirements.lock, pg8000 1.31.2 for Postgres and
redis 5.2.1 for Redis. Timeline: M1 baseline, M2 GPS dead letter
queue, M3 ghost reaper and surge, M4 canonical lock order and fare
journal.

## Runtime layout

1. environment/app holds the business modules. main.py is the entry
   point and service.py assembles the application.
2. db/init/001_schema.sql is the single schema file. The db compose
   service runs postgres:16.4-alpine and applies it at first start.
3. The cache compose service runs redis:7.2-alpine. The api service
   serves real TCP HTTP through ThreadingHTTPServer on port 8080.
4. The solve service mounts only environment/app. The verify service
   mounts the app, tests, fixtures and db/init, and runs the full
   suite with REQUIRE_LIVE_INFRA=1 against db, cache and api.
5. All services share one internal bridge network. Health checks use
   pg_isready for db, redis-cli ping for cache, and GET /health for
   api. GET /health probes Postgres with SELECT 1 through pg8000 and
   Redis with PING through redis-py when those endpoints are set.
6. When PGHOST is set, writes land in Postgres through pg8000.dbapi
   with connections closed in finally blocks. When REDIS_HOST is set,
   presence and lookup writes go to Redis through redis.Redis with
   clients closed in finally blocks. Offline runs leave both unset.

## Incident symptoms

1. GPS pings with NaN or infinite coordinates, (0, 0) null island
   points, out of range coordinates and stale timestamps enter the
   pipeline with no quarantine. The queue never drains to lag 0.
2. Drivers stop sending heartbeats but stay in supply forever. Ghost
   drivers skew every surge multiplier in their grid cell.
3. Trip acceptance takes locks trip first then driver, opposite to
   the fare path, and never checks contention. One trip can be
   assigned to many drivers.
4. Fare reconciliation ignores the idempotency key, so a client retry
   double charges. Trip rows can be edited or deleted in place.

Seeded outage size: 4000 pings, 180 drivers, 600 trips, seed 416983.
The incident sample and counts are in environment/logs/incident.jsonl.
The scenario numbers are in fixtures/scenario.json.

## Required behavior

gps_ingestor.GpsIngestor(now): ingest(ping) returns a dict with
status accepted or quarantined, code 200 or 422, and reason None or
one of nan_coordinate, null_island, out_of_range, stale_timestamp,
missing_field, malformed_ping. Bad pings land in the dlq list with
their reason and code 422. Ingestion never raises on bad input.
ingest_batch(pings) returns accepted, quarantined, lag and dlq_count.
After a batch, lag is 0. Coordinates at exactly plus or minus 90
latitude and plus or minus 180 longitude are valid. A timestamp more
than 300 seconds old or more than 60 seconds in the future is stale.

spatial_grid: cell_key(lat, lon) floors into 0.01 degree cells.
SpatialGrid.register and heartbeat track drivers. reap_ghosts(now)
removes drivers whose heartbeat age is strictly greater than the 90
second TTL and returns their sorted ids. Age exactly 90 stays alive.
surge_multiplier(supply, demand) is exact: ratio at most 1 gives 1.0,
at most 2 gives 1.25, at most 3 gives 1.5, at most 5 gives 2.0, above
that 3.0. Zero demand gives 1.0. Zero supply with demand gives 3.0.

dispatch_api: canonical_lock_order(driver_id, trip_id) returns the
sorted tuple of driver and trip lock keys. DispatchApi.accept returns
code 200 on success and code 409 with status conflict when the trip
is taken or the driver is busy. parallel_accept over 16 contending
requests yields exactly one acceptance, zero deadlocks and zero
double assignments.

fare_reconciler: register_trip fixes an immutable trip row and its
hash. mutate_trip, delete_trip and re-registering raise
ImmutableTripError. reconcile(trip_id, amount_cents, idempotency_key)
posts once per key; a duplicate key returns status duplicate and
posts nothing. A wrong amount is corrected by a compensating journal
entry so drift_cents() returns to 0. The journal is append only.

service.run_recovery(seed=416983) runs the full seeded outage and
returns measured metrics computed from module state: pings,
accepted_pings, dlq_count, lag, drivers, ghosts_reaped, ghost_count,
surge_example, deadlocks, double_assigned, dispatch_accepted,
dispatch_conflicts, trips, fare_drift_cents, immutable_pct and
journal_entries.

## HTTP contract

1. GET /health returns status ok plus lag, dlq_count, ghost_count
   and the Postgres and Redis probe results.
2. POST /api/v1/gps/ingest returns 200 for an accepted ping and 422
   with a reason for a quarantined ping. Accepted pings persist to
   gps_events and quarantined pings persist to gps_dlq when PGHOST
   is set.
3. POST /api/v1/drivers/heartbeat registers a driver, upserts the
   drivers row, and writes Redis presence with a TTL plus cell set
   membership when REDIS_HOST is set.
4. POST /api/v1/grid/reap reaps ghost drivers and clears their
   database rows and Redis presence.
5. POST /api/v1/trips/accept returns 200 once and 409 on contention.
   The winning assignment persists to the assignments table.
6. POST /api/v1/fares/reconcile takes an Idempotency-Key header,
   posts once per key, and persists trip and journal rows.
7. POST /api/v1/fares/quote returns an itemized quote in cents.
8. GET /api/v1/metrics returns counters, state and infra probes.

## Non-goals

1. No live GPS fleet, no production cluster, no cloud account.
2. No real rider or driver data. All data is synthetic, seed 416983.
3. No extra sweeps beyond the seeded outage and the stated tests.
