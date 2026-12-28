# Mobility dispatch recovery

Scope boundary: fix four coupled modules in environment/app so the
seeded outage recovers to lag 0, zero ghosts, zero deadlocks, zero
double assignments, zero fare drift in cents and 100 percent immutable
trip rows. Dependency footprint: Python 3.12 standard library only for
the application logic. Postgres 16 is declared in compose with
environment/db/schema.sql for the containerized layout. Timeline:
M1 baseline, M2 GPS dead letter queue, M3 ghost reaper and surge,
M4 canonical lock order and fare journal.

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

## Non-goals

1. No live GPS fleet, no production cluster, no cloud account.
2. No real rider or driver data. All data is synthetic, seed 416983.
3. No web framework. The module API above is the contract; HTTP
   status codes appear as result codes only.
4. No extra sweeps beyond the seeded outage and the stated tests.
