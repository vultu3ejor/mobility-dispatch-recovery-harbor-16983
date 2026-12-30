import json
import pathlib
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _common import ENV, ROOT, apply_patch, fresh_copy

# Each mutant: name, file, exact old text, replacement, test class.
MUTANTS = [
    ("ttl_90_to_9000", "spatial_grid.py", "def reap_ghosts(self, now, ttl=90):", "def reap_ghosts(self, now, ttl=9000):", "tests.test_outputs.TestGrid"),
    ("ttl_boundary_ge", "spatial_grid.py", "if now - d[\"last_heartbeat\"] > ttl]\n        for did in ghosts:", "if now - d[\"last_heartbeat\"] >= ttl]\n        for did in ghosts:", "tests.test_outputs.TestGrid"),
    ("ghost_delete_removed", "spatial_grid.py", "        for did in ghosts:\n            del self.drivers[did]", "        for did in ghosts:\n            pass", "tests.test_outputs.TestGrid"),
    ("heartbeat_update_removed", "spatial_grid.py", "self.drivers[driver_id][\"last_heartbeat\"] = ts", "pass", "tests.test_outputs.TestGrid"),
    ("surge_125_to_120", "spatial_grid.py", "return 1.25", "return 1.20", "tests.test_outputs.TestGrid"),
    ("surge_150_to_140", "spatial_grid.py", "return 1.5", "return 1.4", "tests.test_outputs.TestGrid"),
    ("surge_200_to_190", "spatial_grid.py", "return 2.0", "return 1.9", "tests.test_outputs.TestGrid"),
    ("surge_cap_300_to_250", "spatial_grid.py", "    return 3.0", "    return 2.5", "tests.test_outputs.TestGrid"),
    ("surge_ratio_boundary", "spatial_grid.py", "if ratio <= 1.0:", "if ratio < 1.0:", "tests.test_outputs.TestGrid"),
    ("cell_floor_to_round", "spatial_grid.py", "return (math.floor(lat / cell_size), math.floor(lon / cell_size))", "return (round(lat / cell_size), round(lon / cell_size))", "tests.test_outputs.TestGrid"),
    ("nan_check_removed", "gps_ingestor.py", "if not math.isfinite(lat) or not math.isfinite(lon):", "if False:", "tests.test_outputs.TestGps"),
    ("null_island_check_removed", "gps_ingestor.py", "if lat == 0.0 and lon == 0.0:", "if False:", "tests.test_outputs.TestGps"),
    ("lat_range_widened", "gps_ingestor.py", "if lat < -90.0 or lat > 90.0:", "if lat < -900.0 or lat > 900.0:", "tests.test_outputs.TestGps"),
    ("lon_range_widened", "gps_ingestor.py", "if lon < -180.0 or lon > 180.0:", "if lon < -1800.0 or lon > 1800.0:", "tests.test_outputs.TestGps"),
    ("stale_window_widened", "gps_ingestor.py", "STALE_AFTER_S = 300", "STALE_AFTER_S = 300000", "tests.test_outputs.TestGps"),
    ("future_skew_widened", "gps_ingestor.py", "FUTURE_SKEW_S = 60", "FUTURE_SKEW_S = 60000", "tests.test_outputs.TestGps"),
    ("dlq_code_422_to_200", "gps_ingestor.py", "return {\"status\": \"quarantined\", \"code\": 422, \"reason\": reason}", "return {\"status\": \"quarantined\", \"code\": 200, \"reason\": reason}", "tests.test_outputs.TestGps"),
    ("nan_reason_swapped", "gps_ingestor.py", "return self._reject(ping, \"nan_coordinate\")", "return self._reject(ping, \"out_of_range\")", "tests.test_outputs.TestGps"),
    ("lag_off_by_one", "gps_ingestor.py", "    @property\n    def lag(self):\n        return len(self.queue)", "    @property\n    def lag(self):\n        return len(self.queue) + 1", "tests.test_outputs.TestGps"),
    ("lock_order_reversed", "dispatch_api.py", "return tuple(sorted([f\"driver:{driver_id}\", f\"trip:{trip_id}\"]))", "return tuple(sorted([f\"driver:{driver_id}\", f\"trip:{trip_id}\"], reverse=True))", "tests.test_outputs.TestDispatch"),
    ("conflict_code_409_to_200", "dispatch_api.py", "return {\"status\": \"conflict\", \"code\": 409,", "return {\"status\": \"conflict\", \"code\": 200,", "tests.test_outputs.TestDispatch"),
    ("contention_check_removed", "dispatch_api.py", "if trip_id in self.assigned or driver_id in self.busy_drivers:", "if False:", "tests.test_outputs.TestDispatch"),
    ("idempotency_dedupe_removed", "fare_reconciler.py", "if idempotency_key in self.seen_keys:", "if False:", "tests.test_outputs.TestFare"),
    ("compensation_zeroed", "fare_reconciler.py", "diff = trip_amount - amount_cents", "diff = 0", "tests.test_outputs.TestFare"),
    ("drift_always_zero", "fare_reconciler.py", "return journal_total - trip_total", "return 0", "tests.test_outputs.TestFare"),
    ("mutate_allowed", "fare_reconciler.py", "    def mutate_trip(self, trip_id, amount_cents):\n        raise ImmutableTripError(\"trip rows are immutable\")", "    def mutate_trip(self, trip_id, amount_cents):\n        self.trips[trip_id][\"amount_cents\"] = amount_cents", "tests.test_outputs.TestFare"),
    ("delete_allowed", "fare_reconciler.py", "    def delete_trip(self, trip_id):\n        raise ImmutableTripError(\"trip rows are immutable\")", "    def delete_trip(self, trip_id):\n        del self.trips[trip_id]", "tests.test_outputs.TestFare"),
    ("reregister_allowed", "fare_reconciler.py", "        if trip_id in self.trips:\n            raise ImmutableTripError(f\"trip {trip_id} already registered\")", "        if False:\n            raise ImmutableTripError(f\"trip {trip_id} already registered\")", "tests.test_outputs.TestFare"),
    ("surge_ratio2_boundary", "spatial_grid.py", "if ratio <= 2.0:", "if ratio < 2.0:", "tests.test_outputs.TestGrid"),
    ("surge_ratio5_boundary", "spatial_grid.py", "if ratio <= 5.0:", "if ratio < 5.0:", "tests.test_outputs.TestGrid"),
    ("missing_field_reason_swapped", "gps_ingestor.py", "return self._reject(ping, \"missing_field\")", "return self._reject(ping, \"malformed_ping\")", "tests.test_outputs.TestGps"),
    ("batch_quarantine_count_wrong", "gps_ingestor.py", "if r[\"status\"] == \"quarantined\")", "if r[\"status\"] == \"accepted\")", "tests.test_outputs.TestGps"),
    ("busy_driver_check_removed", "dispatch_api.py", "if trip_id in self.assigned or driver_id in self.busy_drivers:", "if trip_id in self.assigned:", "tests.test_outputs.TestDispatch"),
    ("duplicate_posted_cents_nonzero", "fare_reconciler.py", "return {\"status\": \"duplicate\", \"code\": 200, \"posted_cents\": 0}", "return {\"status\": \"duplicate\", \"code\": 200, \"posted_cents\": 1}", "tests.test_outputs.TestFare"),
    ("compensation_sign_flipped", "fare_reconciler.py", "diff = trip_amount - amount_cents", "diff = amount_cents - trip_amount", "tests.test_outputs.TestFare"),
    ("health_always_degraded", "health.py", "return 200 if infra[\"ok\"] else 503", "return 503", "tests.test_outputs.TestSupportModules"),
    ("quote_per_km_zeroed", "fare_math.py", "PER_KM_CENTS = 185", "PER_KM_CENTS = 0", "tests.test_outputs.TestSupportModules"),
    ("earth_radius_shrunk", "geo_math.py", "EARTH_RADIUS_KM = 6371.0088", "EARTH_RADIUS_KM = 637.10088", "tests.test_outputs.TestSupportModules"),
    ("event_hash_constant", "event_log.py", "entry[\"hash\"] = digest_payload(entry)", "entry[\"hash\"] = \"constant\"", "tests.test_outputs.TestSupportModules"),
    ("presence_ttl_zeroed", "cache_store.py", "PRESENCE_TTL_S = 120", "PRESENCE_TTL_S = 0", "tests.test_outputs.TestSupportModules"),
]


def run_one(mutant):
    name, filename, old, new, target = mutant
    tmp, work = fresh_copy()
    try:
        applied = apply_patch(work, "solution/reference.patch")
        if applied.returncode != 0:
            return {"mutant": name, "status": "error",
                    "detail": "reference patch failed"}
        path = work / "environment" / "app" / filename
        text = path.read_text(encoding="utf-8")
        if old not in text:
            return {"mutant": name, "status": "error",
                    "detail": "pattern not found, no-op mutant"}
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        env = dict(ENV, HARBOR_APP_DIR=str(work / "environment" / "app"))
        proc = subprocess.run([sys.executable, "-m", "unittest", target],
                              cwd=work, capture_output=True, text=True,
                              env=env, timeout=120)
        status = "killed" if proc.returncode != 0 else "survived"
        return {"mutant": name, "file": filename, "status": status,
                "test_target": target, "test_exit": proc.returncode}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    started = time.time()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run_one, MUTANTS))
    killed = sum(1 for r in results if r["status"] == "killed")
    total = len(results)
    report = {"total_mutants": total, "killed": killed,
              "survived": total - killed,
              "kill_rate_pct": round(100.0 * killed / total, 2) if total else 0,
              "duration_s": round(time.time() - started, 2),
              "mutants": results}
    (ROOT / "audit" / "mutation_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"mutants total={total} killed={killed} "
          f"kill_rate_pct={report['kill_rate_pct']} "
          f"duration_s={report['duration_s']}")
    for r in results:
        if r["status"] != "killed":
            print("NOT KILLED:", r)
    return 0 if total >= 30 and report["kill_rate_pct"] >= 95 else 1


if __name__ == "__main__":
    raise SystemExit(main())
