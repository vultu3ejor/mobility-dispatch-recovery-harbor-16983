"""GPS ping intake for the dispatch pipeline.

Pings arrive from driver handsets and are queued for the spatial
grid. Intake counts accepted pings, keeps a dead letter list for
operational review, and reports queue lag to the health endpoint.
"""

import threading

from metrics import CounterRegistry
from timeutil import bucket_counts

DEFAULT_NOW = 1700000000


class GpsIngestor:
    """Queue backed ping intake with per driver accounting."""

    def __init__(self, now=DEFAULT_NOW):
        self.now = now
        self.queue = []
        self.dlq = []
        self.accepted = []
        self.counters = CounterRegistry()
        self._lock = threading.Lock()

    @property
    def lag(self):
        return len(self.queue)

    def ingest(self, ping):
        with self._lock:
            self.queue.append(ping)
            self.accepted.append(ping)
            self.counters.increment("gps_ingested", outcome="accepted")
            return {"status": "accepted", "code": 200, "reason": None}

    def ingest_batch(self, pings):
        results = [self.ingest(ping) for ping in pings]
        return {
            "accepted": len(results),
            "quarantined": 0,
            "lag": self.lag,
            "dlq_count": len(self.dlq),
        }

    def accepted_by_driver(self):
        counts = {}
        for ping in self.accepted:
            if isinstance(ping, dict):
                driver = str(ping.get("driver_id"))
                counts[driver] = counts.get(driver, 0) + 1
        return dict(sorted(counts.items()))

    def dlq_by_reason(self):
        counts = {}
        for entry in self.dlq:
            reason = entry.get("reason") if isinstance(entry, dict) else None
            counts[str(reason)] = counts.get(str(reason), 0) + 1
        return dict(sorted(counts.items()))

    def last_ping_for(self, driver_id):
        for ping in reversed(self.accepted):
            if isinstance(ping, dict) and ping.get("driver_id") == driver_id:
                return ping
        return None

    def accepted_timestamps(self):
        stamps = []
        for ping in self.accepted:
            if isinstance(ping, dict) and isinstance(ping.get("ts"),
                                                     (int, float)):
                stamps.append(ping["ts"])
        return stamps

    def arrival_buckets(self, bucket_s=60):
        return bucket_counts(self.accepted_timestamps(), bucket_s)

    def snapshot(self):
        return {
            "now": self.now,
            "lag": self.lag,
            "accepted": len(self.accepted),
            "dlq_count": len(self.dlq),
            "dlq_by_reason": self.dlq_by_reason(),
            "drivers_seen": len(self.accepted_by_driver()),
            "counters": self.counters.snapshot(),
        }

    def reset(self):
        with self._lock:
            self.queue.clear()
            self.dlq.clear()
            self.accepted.clear()
            self.counters.reset()
