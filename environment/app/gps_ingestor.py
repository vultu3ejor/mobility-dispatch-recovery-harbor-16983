class GpsIngestor:
    # Degraded baseline. Every ping is accepted as given. There is no
    # validation and no dead letter queue, so poison pills flow straight
    # into the spatial grid and the queue never drains cleanly.

    def __init__(self, now=1700000000):
        self.now = now
        self.queue = []
        self.dlq = []
        self.accepted = []

    @property
    def lag(self):
        return len(self.queue)

    def ingest(self, ping):
        self.queue.append(ping)
        self.accepted.append(ping)
        return {"status": "accepted", "code": 200, "reason": None}

    def ingest_batch(self, pings):
        results = [self.ingest(p) for p in pings]
        return {
            "accepted": len(results),
            "quarantined": 0,
            "lag": self.lag,
            "dlq_count": len(self.dlq),
        }
