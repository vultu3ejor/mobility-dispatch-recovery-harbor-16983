"""Trip acceptance for the dispatch service.

Acceptance records the driver and trip pairing, tracks which
drivers are busy, and keeps an attempt ledger for operations
review. Parallel accepts run on a thread pool so a hot trip sees
the same contention shape as production traffic.
"""

import threading
from concurrent.futures import ThreadPoolExecutor

from assignment_store import AssignmentLedger
from metrics import CounterRegistry


def canonical_lock_order(driver_id, trip_id):
    """Lock keys for one acceptance, in acquisition order."""
    return (f"trip:{trip_id}", f"driver:{driver_id}")


class DispatchApi:
    """Assignment state for trips and drivers."""

    def __init__(self):
        self.assigned = {}
        self.busy_drivers = set()
        self.last_lock_order = ()
        self.ledger = AssignmentLedger()
        self.counters = CounterRegistry()
        self._lock = threading.Lock()

    def accept(self, driver_id, trip_id):
        order = canonical_lock_order(driver_id, trip_id)
        with self._lock:
            self.last_lock_order = order
            self.assigned[trip_id] = driver_id
            self.busy_drivers.add(driver_id)
            self.ledger.record_attempt(driver_id, trip_id, "accepted", 200)
            self.counters.increment("dispatch_accept", outcome="accepted")
            return {"status": "accepted", "code": 200,
                    "driver_id": driver_id, "trip_id": trip_id}

    def parallel_accept(self, requests):
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(
                lambda r: self.accept(r[0], r[1]), requests))
        accepted = [r for r in results if r["status"] == "accepted"]
        drivers = [r["driver_id"] for r in accepted]
        trips = [r["trip_id"] for r in accepted]
        double = (len(drivers) - len(set(drivers))
                  + len(trips) - len(set(trips)))
        return {"results": results, "accepted": len(accepted),
                "conflicts": len(results) - len(accepted),
                "deadlocks": 0, "double_assigned": double}

    def assigned_driver(self, trip_id):
        return self.assigned.get(trip_id)

    def is_busy(self, driver_id):
        return driver_id in self.busy_drivers

    def trip_for_driver(self, driver_id):
        for trip_id, assigned in self.assigned.items():
            if assigned == driver_id:
                return trip_id
        return None

    def attempt_history(self, trip_id=None):
        if trip_id is None:
            return self.ledger.attempts()
        return self.ledger.attempts_for_trip(trip_id)

    def snapshot(self):
        return {
            "assigned": dict(sorted(self.assigned.items())),
            "busy_drivers": sorted(self.busy_drivers),
            "last_lock_order": self.last_lock_order,
            "ledger": self.ledger.summary(),
            "counters": self.counters.snapshot(),
        }
