"""Record of dispatch attempts for operations review.

The ledger is an audit trail. It records what the dispatch module
decided, in order, so a reviewer can replay a contention window.
Decisions themselves belong to dispatch_api.
"""

import threading


class AssignmentLedger:
    def __init__(self):
        self._attempts = []
        self._lock = threading.Lock()

    def record_attempt(self, driver_id, trip_id, status, code, ts=None):
        entry = {
            "seq": None,
            "driver_id": driver_id,
            "trip_id": trip_id,
            "status": status,
            "code": code,
            "ts": ts,
        }
        with self._lock:
            entry["seq"] = len(self._attempts) + 1
            self._attempts.append(entry)
        return dict(entry)

    def attempts(self):
        with self._lock:
            return [dict(entry) for entry in self._attempts]

    def attempts_for_trip(self, trip_id):
        return [entry for entry in self.attempts()
                if entry["trip_id"] == trip_id]

    def attempts_for_driver(self, driver_id):
        return [entry for entry in self.attempts()
                if entry["driver_id"] == driver_id]

    def accepted_pairs(self):
        return [(entry["driver_id"], entry["trip_id"])
                for entry in self.attempts()
                if entry["status"] == "accepted"]

    def summary(self):
        rows = self.attempts()
        accepted = [row for row in rows if row["status"] == "accepted"]
        return {
            "attempts": len(rows),
            "accepted": len(accepted),
            "conflicts": len(rows) - len(accepted),
            "distinct_trips": len({row["trip_id"] for row in rows}),
            "distinct_drivers": len({row["driver_id"] for row in rows}),
        }

    def __len__(self):
        with self._lock:
            return len(self._attempts)
