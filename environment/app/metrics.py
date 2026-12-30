"""In process counters and simple distribution summaries.

Counters feed the /api/v1/metrics endpoint and the recovery report.
They are process local on purpose. Durable records live in Postgres
and short lived presence data lives in Redis.
"""

import threading
import time


class CounterRegistry:
    """Thread safe named counters with labeled increments."""

    def __init__(self):
        self._values = {}
        self._lock = threading.Lock()

    def increment(self, name, amount=1, **labels):
        key = self._key(name, labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0) + amount
            return self._values[key]

    def value(self, name, **labels):
        with self._lock:
            return self._values.get(self._key(name, labels), 0)

    def snapshot(self):
        with self._lock:
            return dict(sorted(self._values.items()))

    def total_for(self, name):
        prefix = name + "{"
        with self._lock:
            return sum(amount for key, amount in self._values.items()
                       if key == name or key.startswith(prefix))

    def reset(self):
        with self._lock:
            self._values.clear()

    @staticmethod
    def _key(name, labels):
        if not labels:
            return name
        parts = ",".join(f"{k}={labels[k]}" for k in sorted(labels))
        return f"{name}{{{parts}}}"


class Distribution:
    """Collect numeric samples and summarize them on demand."""

    def __init__(self, name):
        self.name = name
        self._samples = []
        self._lock = threading.Lock()

    def observe(self, value):
        with self._lock:
            self._samples.append(float(value))

    def count(self):
        with self._lock:
            return len(self._samples)

    def percentile(self, pct):
        with self._lock:
            ordered = sorted(self._samples)
        if not ordered:
            return None
        rank = max(0, min(len(ordered) - 1,
                          int(round((pct / 100.0) * (len(ordered) - 1)))))
        return ordered[rank]

    def summary(self):
        with self._lock:
            samples = list(self._samples)
        if not samples:
            return {"name": self.name, "count": 0, "min": None,
                    "max": None, "mean": None, "p50": None, "p95": None}
        return {
            "name": self.name,
            "count": len(samples),
            "min": min(samples),
            "max": max(samples),
            "mean": sum(samples) / len(samples),
            "p50": self.percentile(50),
            "p95": self.percentile(95),
        }


class Stopwatch:
    """Context manager that records elapsed milliseconds."""

    def __init__(self, distribution):
        self.distribution = distribution
        self.started = None
        self.elapsed_ms = None

    def __enter__(self):
        self.started = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.elapsed_ms = (time.perf_counter() - self.started) * 1000.0
        self.distribution.observe(self.elapsed_ms)
        return False


def ratio(numerator, denominator):
    """Safe ratio for reporting. A zero denominator reads as 0.0."""
    if not denominator:
        return 0.0
    return numerator / denominator


def pct(part, whole):
    return round(100.0 * ratio(part, whole), 4)
