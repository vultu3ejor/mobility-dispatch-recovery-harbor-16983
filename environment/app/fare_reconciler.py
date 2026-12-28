import hashlib


class ImmutableTripError(Exception):
    pass


def _trip_hash(trip_id, amount_cents):
    raw = f"{trip_id}:{amount_cents}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class FareReconciler:
    # Degraded baseline. Retries post again because the idempotency key
    # is ignored, wrong amounts are never compensated, and trip rows
    # can be edited or deleted in place.

    def __init__(self):
        self.trips = {}
        self.journal = []
        self.seen_keys = set()

    def register_trip(self, trip_id, amount_cents):
        self.trips[trip_id] = {
            "amount_cents": amount_cents,
            "hash": _trip_hash(trip_id, amount_cents),
        }
        return self.trips[trip_id]["hash"]

    def trip_hash(self, trip_id):
        return self.trips[trip_id]["hash"]

    def mutate_trip(self, trip_id, amount_cents):
        self.trips[trip_id]["amount_cents"] = amount_cents
        return {"status": "mutated", "code": 200}

    def delete_trip(self, trip_id):
        del self.trips[trip_id]
        return {"status": "deleted", "code": 200}

    def reconcile(self, trip_id, amount_cents, idempotency_key):
        self.seen_keys.add(idempotency_key)
        self.journal.append({"trip_id": trip_id, "kind": "charge",
                             "amount_cents": amount_cents,
                             "key": idempotency_key})
        return {"status": "posted", "code": 200, "posted_cents": amount_cents}

    def drift_cents(self):
        journal_total = sum(e["amount_cents"] for e in self.journal)
        trip_total = sum(t["amount_cents"] for t in self.trips.values())
        return journal_total - trip_total

    def immutable_pct(self):
        if not self.trips:
            return 100.0
        ok = sum(1 for tid, t in self.trips.items()
                 if t["hash"] == _trip_hash(tid, t["amount_cents"]))
        return 100.0 * ok / len(self.trips)
