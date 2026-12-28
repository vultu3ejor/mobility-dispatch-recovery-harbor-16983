import threading
from concurrent.futures import ThreadPoolExecutor


def canonical_lock_order(driver_id, trip_id):
    return (f"trip:{trip_id}", f"driver:{driver_id}")


class DispatchApi:
    # Degraded baseline. Locks are taken trip first then driver, the
    # reverse of the fare path, and contention is never checked, so a
    # trip can be assigned to several drivers at once.

    def __init__(self):
        self.assigned = {}
        self.busy_drivers = set()
        self.last_lock_order = ()
        self._lock = threading.Lock()

    def accept(self, driver_id, trip_id):
        order = canonical_lock_order(driver_id, trip_id)
        with self._lock:
            self.last_lock_order = order
            self.assigned[trip_id] = driver_id
            self.busy_drivers.add(driver_id)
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
