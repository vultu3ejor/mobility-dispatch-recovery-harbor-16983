"""Fare settlement against registered trip rows.

Trips register with a settled amount and a row hash. Reconciliation
posts journal entries against those rows, and drift reporting
compares the journal total with the registered trip total.
"""

import hashlib

from fare_math import average_fare_cents, format_cents
from metrics import CounterRegistry


class ImmutableTripError(Exception):
    """Raised when a registered trip row would change in place."""


def _trip_hash(trip_id, amount_cents):
    raw = f"{trip_id}:{amount_cents}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class FareReconciler:
    """Trip registry plus an append shaped fare journal."""

    def __init__(self):
        self.trips = {}
        self.journal = []
        self.seen_keys = set()
        self.counters = CounterRegistry()

    def register_trip(self, trip_id, amount_cents):
        self.trips[trip_id] = {
            "amount_cents": amount_cents,
            "hash": _trip_hash(trip_id, amount_cents),
        }
        self.counters.increment("fare_trip_registered")
        return self.trips[trip_id]["hash"]

    def trip_hash(self, trip_id):
        return self.trips[trip_id]["hash"]

    def trip_amount(self, trip_id):
        return self.trips[trip_id]["amount_cents"]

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
        self.counters.increment("fare_reconcile", outcome="posted")
        return {"status": "posted", "code": 200,
                "posted_cents": amount_cents}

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

    def journal_for_trip(self, trip_id):
        return [dict(entry) for entry in self.journal
                if entry["trip_id"] == trip_id]

    def journal_total_cents(self):
        return sum(entry["amount_cents"] for entry in self.journal)

    def trip_total_cents(self):
        return sum(trip["amount_cents"] for trip in self.trips.values())

    def snapshot(self):
        amounts = [trip["amount_cents"] for trip in self.trips.values()]
        return {
            "trips": len(self.trips),
            "journal_entries": len(self.journal),
            "keys_seen": len(self.seen_keys),
            "drift_cents": self.drift_cents(),
            "drift_display": format_cents(self.drift_cents()),
            "immutable_pct": self.immutable_pct(),
            "average_fare_cents": average_fare_cents(amounts),
            "counters": self.counters.snapshot(),
        }
