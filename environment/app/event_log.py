"""Append only in process event log with a hash chain.

Every intake, assignment, and fare action leaves an event here. The
chain makes silent edits visible during a recovery review. Durable
copies of the same facts are written through the database store.
"""

import threading

from serialization import digest_payload, redact

GENESIS = "genesis"


class EventLog:
    def __init__(self):
        self._events = []
        self._lock = threading.Lock()
        self._last_hash = GENESIS

    def append(self, kind, payload, ts=None):
        with self._lock:
            entry = {
                "seq": len(self._events) + 1,
                "kind": kind,
                "ts": ts,
                "payload": redact(payload),
                "prev_hash": self._last_hash,
            }
            entry["hash"] = digest_payload(entry)
            self._events.append(entry)
            self._last_hash = entry["hash"]
            return dict(entry)

    def entries(self, kind=None):
        with self._lock:
            rows = list(self._events)
        if kind is None:
            return rows
        return [row for row in rows if row["kind"] == kind]

    def counts_by_kind(self):
        counts = {}
        for row in self.entries():
            counts[row["kind"]] = counts.get(row["kind"], 0) + 1
        return dict(sorted(counts.items()))

    def verify_chain(self):
        prev = GENESIS
        for row in self.entries():
            if row["prev_hash"] != prev:
                return False
            body = {key: row[key] for key in
                    ("seq", "kind", "ts", "payload", "prev_hash")}
            if digest_payload(body) != row["hash"]:
                return False
            prev = row["hash"]
        return True

    def last_hash(self):
        with self._lock:
            return self._last_hash

    def __len__(self):
        with self._lock:
            return len(self._events)


def summarize_events(log):
    return {
        "events": len(log),
        "by_kind": log.counts_by_kind(),
        "chain_ok": log.verify_chain(),
        "head": log.last_hash()[:16],
    }
